from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEsWithholdingTaxes(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('es')
    def setUpClass(cls):
        super().setUpClass()
        cls.ChartTemplate = cls.env['account.chart.template'].with_company(cls.company_data['company'])
        cls.partner_es = cls.env['res.partner'].create({
            'name': 'ES Supplier',
            'vat': 'ESA12345674',
            'country_id': cls.env.ref('base.es').id,
        })

    def _get_withholding_line(self, tax, move_type):
        move = self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': self.partner_es.id,
            'invoice_date': '2026-01-15',
            'invoice_line_ids': [Command.create({
                'name': 'line',
                'quantity': 1,
                'price_unit': 1000.0,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })
        move.action_post()
        return move.line_ids.filtered(lambda line: line.tax_line_id == tax)

    def test_purchase_withholding_accounts(self):
        """Each purchase withholding posts to the 4751xx sub-account of the return it belongs to,
        so that the balance can be reconciled per tax return (mod. 111, 115 and 216)."""
        expected_accounts = {
            # mod. 111 - employment income
            'account_tax_template_p_irpf21t': 'account_common_475110',
            'account_tax_template_p_irpf21te': 'account_common_475110',
            'account_tax_template_p_irpf19ca': 'account_common_475110',
            # mod. 111 - economic activities
            'account_tax_template_p_irpf15': 'account_common_475120',
            'account_tax_template_p_irpf19': 'account_common_475120',
            'account_tax_template_p_irpf2': 'account_common_475120',
            # mod. 115 - urban property leases
            'account_tax_template_p_irpf19a': 'account_common_475130',
            # mod. 216 - non-residents
            'account_tax_template_p_irpfnrue19p': 'account_common_475150',
        }
        old_account = self.ChartTemplate.ref('account_common_4751')
        for tax_xmlid, account_xmlid in expected_accounts.items():
            tax = self.ChartTemplate.ref(tax_xmlid)
            expected_account = self.ChartTemplate.ref(account_xmlid)
            for move_type in ('in_invoice', 'in_refund'):
                with self.subTest(tax=tax_xmlid, move_type=move_type):
                    withholding_line = self._get_withholding_line(tax, move_type)
                    self.assertEqual(len(withholding_line), 1)
                    self.assertEqual(withholding_line.account_id, expected_account)
                    self.assertNotEqual(withholding_line.account_id, old_account)

    def test_withholding_tax_names(self):
        """The EU non-resident withholding must not be labelled as non-EU."""
        tax = self.ChartTemplate.ref('account_tax_template_p_irpfnrue19p')
        self.assertIn('EU/EEA', tax.with_context(lang='en_US').description)
        self.assertNotIn('outside', tax.with_context(lang='en_US').description)

    def test_deactivated_withholding_taxes(self):
        """Withholdings that do not belong in a mod. 130 are created inactive."""
        for tax_xmlid in (
            'account_tax_template_s_irpf24',
            'account_tax_template_p_irpf24',
        ):
            with self.subTest(tax=tax_xmlid):
                self.assertFalse(self.ChartTemplate.ref(tax_xmlid).active)
        for tax_xmlid in (
            'account_tax_template_s_irpf1',
            'account_tax_template_s_irpf2',
            'account_tax_template_s_irpf19a_activity',
        ):
            with self.subTest(tax=tax_xmlid):
                self.assertTrue(self.ChartTemplate.ref(tax_xmlid).active)
