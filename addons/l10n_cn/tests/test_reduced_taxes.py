from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nCNReducedTaxes(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('cn')
    def setUpClass(cls):
        super().setUpClass()

    def test_reduced_taxes_follow_levy_rate_formula(self):
        for xmlid, price_unit, amount_untaxed, amount_tax in (
            ('l10n_cn_tax_sales_3_R_2', 103.00, 101.00, 2.00),
            ('l10n_cn_tax_sales_3_R_2', 7777.77, 7626.74, 151.03),
            ('l10n_cn_tax_sales_3_R_1_5', 103.00, 101.50, 1.50),
            ('l10n_cn_tax_sales_3_R_1_S', 101.00, 100.00, 1.00),
        ):
            with self.subTest(tax=xmlid, price_unit=price_unit):
                invoice = self._create_invoice(invoice_line_ids=[
                    self._prepare_invoice_line(price_unit=price_unit, tax_ids=self.env['account.chart.template'].ref(xmlid)),
                ])
                self.assertRecordValues(invoice, [{'amount_untaxed': amount_untaxed, 'amount_tax': amount_tax}])
