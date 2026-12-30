# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch

import odoo.tests
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest
from odoo.addons.pos_stripe.models.pos_payment_method import PosPaymentMethod


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderStripe(SelfOrderCommonTest):
    def test_kiosk_payment_notification(self):
        """The payment notification only holds the order id, and only the kiosk of that order reacts to it."""
        stripe_method = self.env['pos.payment.method'].create({
            'name': 'Stripe',
            'journal_id': self.env['account.journal'].search([
                ('type', '=', 'bank'), ('company_id', '=', self.env.company.id),
            ], limit=1).id,
            'use_payment_terminal': 'stripe',
            'stripe_serial_number': 'TEST-SERIAL',
        })
        self.pos_config.write({
            'self_ordering_takeaway': False,
            'self_ordering_mode': 'kiosk',
            'self_ordering_pay_after': 'each',
            'self_ordering_service_mode': 'counter',
            'payment_method_ids': [odoo.Command.set(stripe_method.ids)],
        })
        self.pos_config.with_user(self.pos_user).open_ui()

        capture = {'id': 'pi_test', 'status': 'succeeded', 'amount': stripe_method._stripe_calculate_amount(2.53)}
        with patch.object(PosPaymentMethod, 'stripe_payment_intent', lambda *args: {'client_secret': 'secret'}), \
             patch.object(PosPaymentMethod, 'stripe_capture_payment', lambda *args: capture):
            self.start_tour(self.pos_config._get_self_order_route(), "self_order_kiosk_stripe_payment")

        order = self.pos_config.current_session_id.order_ids
        self.assertEqual(order.state, 'paid')

        self.env.cr.precommit.run()
        messages = [json.loads(message) for message in self.env['bus.bus'].search([
            ('channel', 'like', f'pos_config-{self.pos_config.access_token}'),
        ]).mapped('message')]
        self.assertEqual(
            [message['payload'] for message in messages if message['type'] == 'PAYMENT_STATUS'],
            [{'payment_result': 'Success', 'order_id': order.id}],
        )
