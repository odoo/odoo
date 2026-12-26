# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import Command
from odoo.fields import Datetime
from odoo.tests import tagged

from odoo.addons.base.tests.common import HttpCaseWithUserPortal
from odoo.addons.website_event_sale.tests.common import TestWebsiteEventSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteEventSaleAnswer(HttpCaseWithUserPortal, TestWebsiteEventSaleCommon):

    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.hotel_product, cls.meal_product = cls.env['product.product'].create([{
            'name': 'Hotel Room',
            'list_price': 50,
            'type': 'service',
            'taxes_id': [Command.set(cls.zero_tax.ids)],
        }, {
            'name': 'Vegetarian Meal',
            'list_price': 0,
            'type': 'service',
            'taxes_id': [Command.set(cls.zero_tax.ids)],
        }])
        cls.option_question = cls.env['event.question'].sudo().create({
            'title': 'Options',
            'question_type': 'simple_choice',
            'event_ids': [Command.set(cls.event.ids)],
            'answer_ids': [
                Command.create({'name': 'Hotel', 'product_id': cls.hotel_product.id}),
                Command.create({'name': 'Meal', 'product_id': cls.meal_product.id}),
            ],
        })
        cls.hotel_answer, cls.meal_answer = cls.option_question.answer_ids

    def _register(self, attendees):
        """ Post the registration form of `self.event`, one attendee per given (ticket, answer). """
        name_question = self.event.question_ids.filtered(lambda q: q.question_type == 'name')
        data = {'csrf_token': self.csrf_token()}
        for index, (ticket, answer) in enumerate(attendees, start=1):
            data.update({
                f'{index}-name-{name_question.id}': f'Attendee {index}',
                f'{index}-event_ticket_id': ticket.id,
                f'{index}-simple_choice-{self.option_question.id}': answer.id,
            })
        self.url_open(f'/event/{self.event.id}/registration/confirm', data=data)
        # Like the website controllers, update the cart with sudo
        return self.ticket.sudo().registration_ids.sale_order_id

    def test_answer_product_follows_ticket(self):
        """ The answer products are sold under the ticket line of their attendees: they cannot be
        removed on their own, and they are removed with the attendees of the ticket. """
        self.authenticate(None, None)
        order = self._register([(self.ticket, self.hotel_answer), (self.ticket, self.hotel_answer)])
        ticket_line = order.order_line.filtered('event_ticket_id')
        hotel_line = order.order_line - ticket_line
        self.assertEqual(hotel_line.product_id, self.hotel_product)
        self.assertEqual(hotel_line.linked_line_id, ticket_line)
        self.assertEqual(hotel_line.product_uom_qty, 2)
        self.assertTrue(hotel_line._is_sold_with_event_ticket())
        self.assertFalse(ticket_line._is_sold_with_event_ticket())

        values = order._cart_update_line_quantity(hotel_line.id, 0)
        self.assertTrue(values.get('warning'))
        self.assertEqual(hotel_line.product_uom_qty, 2, "The answer product cannot be removed on its own")

        order._cart_update_line_quantity(ticket_line.id, 1)
        self.assertEqual(len(ticket_line.registration_ids.filtered(lambda r: r.state != 'cancel')), 1)
        self.assertEqual(hotel_line.product_uom_qty, 1, "The answer product of the cancelled attendee is removed")

    def test_answer_product_zero_price(self):
        """ Like the tickets, the free answer products are sold on websites preventing the sale of
        products without price. """
        self.website.sudo().write({'prevent_sale': True, 'prevent_sale_for': 'zero_price'})
        self.authenticate(None, None)
        order = self._register([(self.ticket, self.meal_answer)])
        meal_line = order.order_line.filtered(lambda line: line.product_id == self.meal_product)
        self.assertEqual(meal_line.product_uom_qty, 1)
        self.assertEqual(meal_line.linked_line_id.event_ticket_id, self.ticket)

    def test_answer_price_without_tickets(self):
        """ The answer products are only sold under tickets: their price is not shown on the
        registration form of an event without tickets. """
        event_without_tickets = self.env['event.event'].sudo().create({
            'name': 'Free Event',
            'date_begin': Datetime.now() + timedelta(days=5),
            'date_end': Datetime.now() + timedelta(days=6),
            'website_published': True,
        })
        self.option_question.sudo().event_ids = [Command.link(event_without_tickets.id)]
        self.authenticate(None, None)

        for event, ticket_id, price_shown in ((self.event, self.ticket.id, True), (event_without_tickets, 0, False)):
            with self.subTest(event=event.name):
                form = self.make_jsonrpc_request(f'/event/{event.id}/registration/new', {f'nb_register-{ticket_id}': 1})
                self.assertIn('Hotel', form)
                if price_shown:
                    self.assertIn('Hotel (+', form)
                else:
                    self.assertNotIn('Hotel (+', form)
