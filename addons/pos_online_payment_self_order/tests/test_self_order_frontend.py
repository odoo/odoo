# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

import odoo.tests
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderFrontendMobile(SelfOrderCommonTest):
    def test_online_payment_notification_has_no_order_data(self):
        """All the self-order customers listen to this channel, so it must only receive the order id."""
        provider = self.env['payment.provider'].create({'name': 'Dummy', 'code': 'none', 'state': 'test', 'is_published': True})
        online_method = self.env['pos.payment.method'].create({
            'name': 'Online',
            'is_online_payment': True,
            'online_payment_provider_ids': [odoo.Command.set(provider.ids)],
        })
        self.pos_config.write({
            'payment_method_ids': [odoo.Command.set(online_method.ids)],
            'self_ordering_mode': 'kiosk',
            'self_ordering_pay_after': 'each',
            'self_ordering_service_mode': 'counter',
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        order = self.make_jsonrpc_request('/pos-self-order/process-new-order/kiosk/', {
            'access_token': self.pos_config.access_token,
            'table_identifier': None,
            'order': {
                'take_away': False,
                'lines': [{'product_id': self.cola.id, 'qty': 1, 'uuid': 'cola-line', 'full_product_name': 'Coca-Cola'}],
            },
        })

        self.url_open(f"/pos/pay/{order['id']}?access_token={order['access_token']}")

        self.env.cr.precommit.run()
        messages = [json.loads(message) for message in self.env['bus.bus'].search([
            ('channel', 'like', f'pos_config-{self.pos_config.access_token}'),
        ]).mapped('message')]
        self.assertEqual(
            [message['payload'] for message in messages if message['type'] == 'ONLINE_PAYMENT_STATUS'],
            [{'status': 'progress', 'order_id': order['id']}],
        )
