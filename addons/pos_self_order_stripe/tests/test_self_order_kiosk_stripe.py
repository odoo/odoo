# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

import odoo.tests
from odoo import fields
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest
from odoo.tests import Command

@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderKioskStripe(SelfOrderCommonTest):
    def test_self_order_kiosk_stripe(self):
        self.pos_config.write({
            'takeaway': True,
            'self_ordering_takeaway': True,
            'self_ordering_mode': 'kiosk',
            'self_ordering_pay_after': 'each',
            'self_ordering_service_mode': 'table',
        })
        stripe = self.env['pos.payment.method'].create({
            'name': 'Stripe',
            'use_payment_terminal': 'stripe',
        })

        self.env['pos.payment.method'].create({
            'name': 'Stripe 2',
            'use_payment_terminal': 'stripe',
        })

        self.pos_config.write({
            'payment_method_ids': [Command.set([stripe.id])]
        })

        res = self.pos_config.load_self_data()
        self.assertEqual(len(res['pos.payment.method']['data']), 1, 'Only one payment method should be loaded')
        self.assertEqual(res['pos.payment.method']['data'][0]['name'], 'Stripe', 'The loaded payment method should be Stripe')

    def test_self_order_kiosk_stripe_payment_creates_picking(self):
        stripe = self.env['pos.payment.method'].create({
            'name': 'Stripe',
            'use_payment_terminal': 'stripe',
            'journal_id': self.bank_journal.id,
        })
        self.pos_config.write({
            'self_ordering_mode': 'kiosk',
            'payment_method_ids': [Command.set(stripe.ids)],
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        order = self.env['pos.order'].create({
            'session_id': self.pos_config.current_session_id.id,
            'date_order': fields.Datetime.now(),
            'amount_total': 2.2,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
            'lines': [Command.create({
                'product_id': self.cola.id,
                'qty': 1,
                'price_unit': 2.2,
                'price_subtotal': 2.2,
                'price_subtotal_incl': 2.2,
            })],
        })
        order._ensure_access_token()

        stripe_confirmation = {'id': 'pi_kiosk', 'status': 'succeeded', 'amount': stripe._stripe_calculate_amount(2.2)}
        with patch('odoo.addons.pos_stripe.models.pos_payment_method.PosPaymentMethod.stripe_capture_payment', return_value=stripe_confirmation):
            self.make_jsonrpc_request('/pos-self-order/stripe-capture-payment/', {
                'access_token': self.pos_config.access_token,
                'order_access_token': order.access_token,
                'payment_intent_id': 'pi_kiosk',
                'payment_method_id': stripe.id,
            })

        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.picking_ids.state, 'done')
        self.assertEqual(order.picking_ids.move_ids.product_id, self.cola)
        self.assertEqual(self.cola.qty_available, -1)
        self.assertTrue(order.is_total_cost_computed)
