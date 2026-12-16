# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo.tests
from odoo import Command
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfOrderPaymentMethod(SelfOrderCommonTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.terminal_electronic_payment = cls.env['pos.electronic.payment'].create({
            'name': 'Stripe',
            'payment_provider': 'stripe',
            'integration_type': 'terminal',
        })
        cls.terminal_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Terminal',
            'journal_id': cls.bank_journal.id,
            'type': 'bank',
            'electronic_payment_id': cls.terminal_electronic_payment.id,
        })
        cls.cash_journal = cls.env['account.journal'].create({
            'name': 'Cash',
            'type': 'cash',
            'company_id': cls.pos_config.company_id.id,
            'code': 'CASH',
        })
        cls.cash_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'journal_id': cls.cash_journal.id
        })

        cls.pos_config.write(
            {
                "payment_method_ids": [Command.link(cls.terminal_payment_method.id)],
            }
        )

    def test_self_order_kiosk_loads_terminal_payment_method(self):
        self.pos_config.write({"self_ordering_mode": "kiosk"})

        data = self.pos_config.payment_method_ids._load_pos_self_metadata({'pos.config': {'records': self.pos_config}})
        payment_methods_to_load = data['pos.payment.method']['records']

        self.assertEqual(len(payment_methods_to_load), 1)
        self.assertEqual(payment_methods_to_load.id, self.terminal_payment_method.id)
        self.assertTrue(self.pos_config.has_valid_self_payment_method())

    def test_self_order_non_kiosk_does_not_load_payment_method(self):
        for ordering_mode in ["mobile", "consultation"]:
            self.pos_config.write({"self_ordering_mode": ordering_mode})

            data = self.pos_config.payment_method_ids._load_pos_self_metadata({'pos.config': {'records': self.pos_config}})
            payment_methods_to_load = data['pos.payment.method']['records']

            self.assertEqual(len(payment_methods_to_load), 0)
            self.assertFalse(self.pos_config.has_valid_self_payment_method())

    def test_cash_machine_payment_method_allowed_for_kiosk(self):
        self.cash_payment_method.write({
            "payment_method_type": "cash_machine",
            "payment_provider": "cashdro",
        })
        self.pos_config.write(
            {
                "self_ordering_mode": "kiosk",
                "payment_method_ids": [Command.link(self.cash_payment_method.id)],
            }
        )
