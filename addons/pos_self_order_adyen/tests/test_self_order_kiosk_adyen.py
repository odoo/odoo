# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch

import odoo.tests
from odoo import fields
from odoo.tests import Command

from odoo.addons.pos_adyen.models.pos_payment_method import PosPaymentMethod
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderKioskAdyen(SelfOrderCommonTest):
    def test_self_order_kiosk_adyen_payment_creates_picking(self):
        adyen = self.env['pos.payment.method'].create({
            'name': 'Adyen',
            'use_payment_terminal': 'adyen',
            'adyen_terminal_identifier': 'P400Plus-123456789',
            'journal_id': self.bank_journal.id,
        })
        self.pos_config.write({
            'self_ordering_mode': 'kiosk',
            'payment_method_ids': [Command.set(adyen.ids)],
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

        sale_id, service_id, transaction_id = 'Kiosk', '1234567890', 'Kiosk-0001'
        pos_hmac = adyen._get_hmac(sale_id, service_id, adyen.adyen_terminal_identifier, transaction_id)
        notification = {'SaleToPOIResponse': {
            'MessageHeader': {
                'ProtocolVersion': '3.0',
                'MessageClass': 'Service',
                'MessageType': 'Response',
                'MessageCategory': 'Payment',
                'SaleID': sale_id,
                'ServiceID': service_id,
                'POIID': adyen.adyen_terminal_identifier,
            },
            'PaymentResponse': {
                'Response': {
                    'Result': 'Success',
                    'AdditionalResponse': f'metadata.pos_hmac={pos_hmac}&metadata.self_order_id={order.id}',
                },
                'SaleData': {'SaleTransactionID': {'TransactionID': transaction_id}},
                'PaymentResult': {
                    'AmountsResp': {'AuthorizedAmount': 2.2},
                    'PaymentInstrumentData': {'CardData': {'PaymentBrand': 'mc'}},
                },
            },
        }}
        with patch.object(PosPaymentMethod, '_proxy_adyen_request_direct', return_value=True):
            response = self.url_open(
                '/pos_adyen/notification',
                data=json.dumps(notification),
                headers={'Content-Type': 'application/json'},
            )
        self.assertNotIn('error', response.json())

        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.picking_ids.state, 'done')
        self.assertEqual(order.picking_ids.move_ids.product_id, self.cola)
        self.assertEqual(self.cola.qty_available, -1)
        self.assertTrue(order.is_total_cost_computed)
