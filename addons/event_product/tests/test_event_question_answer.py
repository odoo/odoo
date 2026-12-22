# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.event_product.tests.common import TestEventProductCommon


@tagged('post_install', '-at_install')
class TestEventQuestionAnswer(TestEventProductCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.hotel_product = cls.env['product.product'].create({
            'name': 'Hotel',
            'list_price': 100,
            'type': 'service',
        })
        cls.test_event = cls.env['event.event'].create({'name': 'TestEventQuestionAnswer'})
        cls.hotel_question = cls.env['event.question'].create({
            'title': 'Hotel',
            'question_type': 'simple_choice',
            'event_ids': [Command.set(cls.test_event.ids)],
            'answer_ids': [
                Command.create({'name': 'Hotel', 'product_id': cls.hotel_product.id, 'max_quantity': 3}),
                Command.create({'name': 'No hotel'}),
            ],
        })
        cls.hotel_answer = cls.hotel_question.answer_ids[0]

    def _create_registrations(self, count, state='open'):
        return self.env['event.registration'].create([{
            'event_id': self.test_event.id,
            'name': f'Attendee {index}',
            'state': state,
            'registration_answer_ids': [Command.create({
                'question_id': self.hotel_question.id,
                'value_answer_id': self.hotel_answer.id,
            })],
        } for index in range(count)])

    def test_answer_product(self):
        """ The product of an answer is sold under the ticket of the attendee: it cannot be a
        registration product, which needs its own ticket, nor a combo, which needs its choices. """
        combo_product = self.env['product.product'].create({
            'name': 'Welcome Pack',
            'type': 'combo',
            'combo_ids': [Command.create({
                'name': 'Goodies',
                'combo_item_ids': [Command.create({'product_id': self.hotel_product.id})],
            })],
        })
        for product in (self.event_product, combo_product):
            with self.subTest(product=product.name), self.assertRaises(ValidationError):
                self.hotel_answer.product_id = product

    def test_answer_max_quantity(self):
        """ The maximum of an answer cannot be lower than the number of times it is selected by
        confirmed attendees, who can then still be updated, e.g. checked in. """
        registrations = self._create_registrations(2)
        self._create_registrations(1, state='cancel')

        with self.assertRaises(ValidationError):
            self.hotel_answer.max_quantity = 1
        self.hotel_answer.max_quantity = 2

        registrations.action_set_done()
        self.assertEqual(set(registrations.mapped('state')), {'done'})

        # The maximum is still checked on new selections
        with self.assertRaises(ValidationError):
            self._create_registrations(1)
