from odoo.tests import tagged

from odoo.addons.l10n_in.tests.common import L10nInTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestTdsDeductionAlert(L10nInTestInvoicingCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_a.l10n_in_pan_entity_id.tds_deduction = 'lower'

    def test_payment_register_wizard_tds_deduction_alert(self):
        bill = self._init_inv('in_invoice', partner=self.partner_a)
        wizard = self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=bill.ids,
        ).create({})
        wizard.withhold = 'withhold'
        self.assertEqual(
            wizard.actionable_errors['l10n_in_tds_deduction']['message'],
            "As per the vendor's PAN, TDS should be deducted at a lower rate.",
        )

    def test_payment_tds_deduction_alert(self):
        payment = self.env['account.payment'].create({
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'amount': 1000.0,
        })
        payment.withhold = 'withhold_pay'
        with self.subTest("No vendor"):
            self.assertEqual(
                payment.alerts['l10n_in_tds_deduction']['message'],
                "Since the vendor or their PAN is missing, TDS should be deducted at a higher rate.",
            )
        with self.subTest("Vendor with lower deduction PAN"):
            payment.partner_id = self.partner_a
            self.assertEqual(
                payment.alerts['l10n_in_tds_deduction']['message'],
                "As per the vendor's PAN, TDS should be deducted at a lower rate.",
            )
        with self.subTest("Posted payment"):
            payment.action_post()
            self.assertNotIn('l10n_in_tds_deduction', payment.alerts or {})
