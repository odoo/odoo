from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nCNReducedTaxes(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('cn')
    def setUpClass(cls):
        super().setUpClass()

    def test_reduced_taxes_on_tax_included_price(self):
        for xmlid, price_unit, amount_untaxed, amount_tax in (
            ('l10n_cn_tax_sales_3_R_2', 103.00, 100.98, 2.02),
            ('l10n_cn_tax_sales_3_R_2', 7777.77, 7625.26, 152.51),
            ('l10n_cn_tax_sales_3_R_1_5', 103.00, 101.48, 1.52),
            ('l10n_cn_tax_sales_3_R_1', 101.00, 100.00, 1.00),
            ('l10n_cn_tax_sales_3_R_1_S_O', 101.00, 100.00, 1.00),
        ):
            with self.subTest(tax=xmlid, price_unit=price_unit):
                invoice = self._create_invoice(invoice_line_ids=[
                    self._prepare_invoice_line(price_unit=price_unit, tax_ids=self.env['account.chart.template'].ref(xmlid)),
                ])
                self.assertRecordValues(invoice, [{'amount_untaxed': amount_untaxed, 'amount_tax': amount_tax}])

    def test_new_branch_keeps_its_parent_price_include(self):
        company = self.company_data['company']
        self.assertEqual(company.account_price_include, 'tax_included')
        company.account_price_include = 'tax_excluded'

        branch = self.env['res.company'].create({'name': 'CN branch', 'parent_id': company.id})
        self.env.cr.precommit.run()

        self.assertEqual(branch.account_price_include, 'tax_excluded')
