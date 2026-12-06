# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo.tests
from odoo import Command
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest
from odoo.addons.pos_online_payment.tests.online_payment_common import OnlinePaymentCommon


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderOnlinePaymentMethod(SelfOrderCommonTest, OnlinePaymentCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.online_payment_method = cls.env["pos.payment.method"].create({
            "name": "Online",
            "journal_id": cls.bank_journal.id,
            "type": 'online',
            "online_payment_provider_ids": [Command.set([cls.dummy_provider.id])],
        })

        cls.pos_config.write(
            {
                "self_order_online_payment_method_id": cls.online_payment_method.id,
                "payment_method_ids": [Command.set([cls.online_payment_method.id])],
            }
        )

    def test_self_order_kiosk_loads_online_payment_method(self):
        self.pos_config.write({"self_ordering_mode": "kiosk"})

        data_to_load = self.pos_config._load_self_metadata()
        payment_methods_to_load = data_to_load['pos.payment.method']['records']

        self.assertEqual(len(payment_methods_to_load), 1)
        self.assertEqual(payment_methods_to_load[0].id, self.online_payment_method.id)
        self.assertTrue(self.pos_config.has_valid_self_payment_method())

    def test_self_order_mobile_loads_online_payment_method_from_config(self):
        self.pos_config.write({
            "self_ordering_mode": "mobile",
            "payment_method_ids": [Command.set([])],
        })

        data_to_load = self.pos_config._load_self_metadata()
        payment_methods_to_load = data_to_load['pos.payment.method']['records']

        self.assertEqual(len(payment_methods_to_load), 1)
        self.assertEqual(payment_methods_to_load[0].id, self.online_payment_method.id)
        self.assertTrue(self.pos_config.has_valid_self_payment_method())

    def test_self_order_kiosk_does_not_load_online_payment_method_from_config(self):
        self.pos_config.write({
            "self_ordering_mode": "kiosk",
            "payment_method_ids": [Command.set([])],
        })

        data_to_load = self.pos_config._load_self_metadata()
        payment_methods_to_load = data_to_load['pos.payment.method']['records']

        self.assertEqual(len(payment_methods_to_load), 0)
        self.assertFalse(self.pos_config.has_valid_self_payment_method())
