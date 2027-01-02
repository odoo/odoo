from datetime import timedelta

from odoo.fields import Datetime
from odoo.tools import mute_logger
from odoo.addons.base.tests.common import HttpCaseWithUserPortal
from odoo.tests import tagged

from odoo.addons.website_event_sale.tests.common import TestWebsiteEventSaleCommon


class TestWebsiteEventSale(HttpCaseWithUserPortal, TestWebsiteEventSaleCommon):

    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    def test_website_event_sale_free_tickets(self):
        """ Test saleorder is not created for tickets free tickets """
        self.authenticate(None, None)
        free_ticket = self.env['event.event.ticket'].sudo().create({
            'event_id': self.event.id,
            'name': 'Free',
            'product_id': self.product_event.id,
            'price': 0,
        })
        event_questions = self.event.question_ids
        event_registration_count = len(self.event.registration_ids)
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        phone_question = event_questions.filtered(lambda q: q.question_type == 'phone')
        existing_so = self.env['sale.order'].search([])
        self.url_open(f'/event/{self.event.id}/registration/confirm', data={
            f'1-name-{name_question.id}': 'Bob',
            f'1-email-{email_question.id}': 'bob@test.lan',
            f'1-phone-{phone_question.id}': '8989898989',
            '1-event_ticket_id': free_ticket.id,
            'csrf_token': self.csrf_token(),
        })
        self.assertEqual(self.env['sale.order'].search([]), existing_so, "Sale order should not be created for the free tickets")
        self.assertEqual(len(self.event.registration_ids), event_registration_count + 1)

    def test_website_event_sale_free_paid_mix(self):
        """ Test saleorder is created if paid ticket selected """
        self.authenticate(None, None)
        free_ticket = self.env['event.event.ticket'].sudo().create({
            'event_id': self.event.id,
            'name': 'Free',
            'product_id': self.product_event.id,
            'price': 0,
        })
        event_questions = self.event.question_ids
        event_registration_count = len(self.event.registration_ids)
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        phone_question = event_questions.filtered(lambda q: q.question_type == 'phone')
        self.url_open(f'/event/{self.event.id}/registration/confirm', data={
            f'1-name-{name_question.id}': 'Bob',
            f'1-email-{email_question.id}': 'bob@test.lan',
            f'1-phone-{phone_question.id}': '8989898989',
            '1-event_ticket_id': self.ticket.id,
            f'2-name-{name_question.id}': 'joe',
            f'2-email-{email_question.id}': 'joe@test.lan',
            f'2-phone-{phone_question.id}': '8989898988',
            '2-event_ticket_id': free_ticket.id,
            'csrf_token': self.csrf_token(),
        })

        self.assertEqual(len(self.event.registration_ids), event_registration_count + 2)
        self.assertTrue(self.env['sale.order'].search([
            ('order_line.event_ticket_id', '=', self.ticket.id),
            ('order_line.event_ticket_id', '=', free_ticket.id)
        ]), "Sale order should be created for the free/paid tickets mix")

    @mute_logger('odoo.http')  # the forged tickets are rejected with a UserError
    def test_website_event_sale_closed_ticket(self):
        """ A visitor cannot register on a ticket whose sales window is closed by
        forging its id in the registration request, neither to attend for free
        (closed free tier, no order and no payment) nor to underpay (closed
        cheaper tier). """
        self.authenticate(None, None)
        free_ticket, early_bird_ticket = self.env['event.event.ticket'].sudo().create([{
            'event_id': self.event.id,
            'name': 'Free Pass',
            'product_id': self.product_event.id,
            'price': 0,
            'end_sale_datetime': Datetime.now() - timedelta(days=1),
        }, {
            'event_id': self.event.id,
            'name': 'Early Bird',
            'product_id': self.product_event.id,
            'price': 10,
            'end_sale_datetime': Datetime.now() - timedelta(days=1),
        }])
        event_questions = self.event.question_ids
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        existing_so = self.env['sale.order'].search([])
        event_registration_count = len(self.event.registration_ids)

        for ticket in (free_ticket, early_bird_ticket):
            with self.subTest(ticket=ticket.name):
                self.url_open(f'/event/{self.event.id}/registration/confirm', data={
                    f'1-name-{name_question.id}': 'Bob',
                    f'1-email-{email_question.id}': 'bob@test.lan',
                    '1-event_ticket_id': ticket.id,
                    'csrf_token': self.csrf_token(),
                })
                self.assertFalse(
                    ticket.registration_ids,
                    "No registration should be created on a ticket out of its sales window",
                )

        self.assertEqual(len(self.event.registration_ids), event_registration_count)
        self.assertEqual(self.env['sale.order'].search([]), existing_so)

    def test_website_event_sale_giftcard_covers_full_cost(self):
        """Test saleorder is not auto confirmed if the gift card in the card can fully cover the cost"""
        self.authenticate(None, None)
        event_questions = self.event.question_ids
        event_registration_count = len(self.event.registration_ids)
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        phone_question = event_questions.filtered(lambda q: q.question_type == 'phone')

        paid_ticket_1 = self.env['event.event.ticket'].sudo().create({
            'event_id': self.event.id,
            'name': 'Paid_1',
            'product_id': self.product_event.id,
            'price': 50,
        })

        paid_ticket_2 = self.env['event.event.ticket'].sudo().create({
            'event_id': self.event.id,
            'name': 'Paid_2',
            'product_id': self.product_event.id,
            'price': 200,
        })

        self.pricelist.sudo().write({
                    'item_ids': [(5, 0, 0), (0, 0, {
                        'applied_on': '3_global',
                        'compute_price': 'discount',
                        'price_discount': 100,
                    })],
                    'name': 'Full discount',
        })
        # There must be an event in the cart to apply the pricelist on it
        self.url_open(f'/event/{self.event.id}/registration/confirm', data={
            f'1-name-{name_question.id}': 'Bob',
            f'1-email-{email_question.id}': 'bob@test.lan',
            f'1-phone-{phone_question.id}': '8989898989',
            '1-event_ticket_id': paid_ticket_1.id,
            'csrf_token': self.csrf_token(),
        })

        self.url_open('/shop/change_pricelist', data={
            'pricelist_id': self.pricelist.id,
            'csrf_token': self.csrf_token(),
        })

        last_so = self.env['sale.order'].search([], order='id desc', limit=1)
        self.assertTrue(last_so.state == 'draft', "Apply pricelist with 100% discount should not auto-confirm the SO")

        self.url_open(f'/event/{self.event.id}/registration/confirm', data={
            f'2-name-{name_question.id}': 'Bob',
            f'2-email-{email_question.id}': 'bob@test.lan',
            f'2-phone-{phone_question.id}': '8989898989',
            '2-event_ticket_id': paid_ticket_2.id,
            'csrf_token': self.csrf_token(),
        })

        last_so = self.env['sale.order'].search([], order='id desc', limit=1)
        self.assertEqual(len(self.event.registration_ids), event_registration_count + 2)
        self.assertTrue(last_so.state == 'draft', "The status of unpaid events should be draft")

    def test_website_event_sale_mandatory_signup_single_partner(self):
        """ Event registration must not pre-create a partner when signup is mandatory. """
        self.website.sudo().account_on_checkout = 'mandatory'
        self.authenticate(None, None)
        event_questions = self.event.question_ids
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        phone_question = event_questions.filtered(lambda q: q.question_type == 'phone')
        attendee_email = 'new.attendee@test.lan'
        Partner = self.env['res.partner'].with_context(active_test=False)
        existing_matching_partners = Partner.search([('email', '=', attendee_email)])
        self.assertFalse(existing_matching_partners, "The attendee is unknown before the registration.")
        response = self.url_open(f'/event/{self.event.id}/registration/confirm', data={
            f'1-name-{name_question.id}': 'New Attendee',
            f'1-email-{email_question.id}': attendee_email,
            f'1-phone-{phone_question.id}': '8989898989',
            '1-event_ticket_id': self.ticket.id,
            'csrf_token': self.csrf_token(),
        })
        self.assertTrue(
            response.url.endswith('/web/login?redirect=/shop/checkout'),
            f"Public user must be sent to the login/signup step before checkout, got {response.url} instead",
        )

        new_matching_partners = Partner.search([('email', '=', attendee_email)])
        self.assertFalse(
            new_matching_partners,
            "No partner should be pre-created for the attendee when signup is mandatory, "
            "the signup step is responsible for creating it.",
        )
        last_so = self.env['sale.order'].search(
            [('order_line.event_ticket_id', '=', self.ticket.id)], order='id desc', limit=1,
        )
        self.assertTrue(last_so, "The paid event registration must create a sale order.")
        self.assertTrue(
            last_so.partner_id.is_public,
            "The cart must remain anonymous so that signup can assign its own partner to it.",
        )

    def test_website_event_ticket_limit_cart(self):
        """ Test that the ticket limit per order includes tickets already in the cart.

        Adding tickets should preserve existing details. """
        self.authenticate(None, None)

        self.ticket.sudo().write({'limit_max_per_order': 1})

        event_questions = self.event.question_ids
        name_question = event_questions.filtered(lambda q: q.question_type == 'name')
        email_question = event_questions.filtered(lambda q: q.question_type == 'email')
        phone_question = event_questions.filtered(lambda q: q.question_type == 'phone')

        def add_ticket_to_cart(name):
            self.url_open(f'/event/{self.event.id}/registration/confirm', data={
                f'1-name-{name_question.id}': name,
                f'1-email-{email_question.id}': f'{name.lower()}@test.lan',
                f'1-phone-{phone_question.id}': '8989898989',
                '1-event_ticket_id': self.ticket.id,
                'csrf_token': self.csrf_token(),
            })

        event_page = self.url_open(f'/event/{self.event.id}/register').text
        self.assertIn('(Max. 1)', event_page)

        # Add 1 ticket to the cart
        add_ticket_to_cart('Bob')
        cart = self.env['sale.order'].search(
            [('order_line.event_ticket_id', '=', self.ticket.id)], order='id desc', limit=1,
        )
        self.assertEqual(sum(cart.order_line.mapped('product_uom_qty')), 1)

        event_page = self.url_open(f'/event/{self.event.id}/register').text
        self.assertIn('(Max. 0)', event_page, "The cart already holds the limit per order.")
        # Even if the UI limit is outdated, the user should not be able to book more than what is
        # allowed with this route
        response_html = self.make_jsonrpc_request(f'/event/{self.event.id}/registration/new', {
            f'nb_register-{self.ticket.id}': '1',
        })
        self.assertIn(
            'You cannot order more than available seats',
            response_html,
            "The registration modal should be blocked because the cart already contains the max limit.",
        )

        # Raising the limit allows 1 more ticket, asking the details of the new attendee only
        self.ticket.sudo().write({'limit_max_per_order': 2})
        event_page = self.url_open(f'/event/{self.event.id}/register').text
        self.assertIn('(Max. 1)', event_page, "Only 1 more ticket fits in the limit per order.")
        response_html = self.make_jsonrpc_request(f'/event/{self.event.id}/registration/new', {
            f'nb_register-{self.ticket.id}': '1',
        })
        self.assertNotIn('You cannot order more than available seats', response_html)
        self.assertIn('name="1-event_ticket_id"', response_html)
        self.assertNotIn(
            'name="2-event_ticket_id"', response_html,
            "Tickets already in the cart should not be asked again as new attendees.",
        )

        add_ticket_to_cart('Alice')
        self.env.invalidate_all()
        self.assertEqual(
            sum(cart.order_line.mapped('product_uom_qty')), 2,
            "The cart should only contain the ticket already in it and the new one.",
        )
        event_page = self.url_open(f'/event/{self.event.id}/register').text
        self.assertIn('(Max. 0)', event_page, "The cart already holds the limit per order.")
