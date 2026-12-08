from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestGccInvoiceSimplified(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('om')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].vat = 'OM1234567890'

    def _render_html(self, invoice):
        html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0]
        return ' '.join(html.decode().split())

    def test_om_simplified_tax_invoice_threshold(self):
        for price_unit, expected_simplified in ((499.999, True), (500.0, False)):
            with self.subTest(price_unit=price_unit):
                invoice = self._create_invoice_one_line(price_unit=price_unit, post=True)
                self.assertEqual(invoice._l10n_gcc_invoice_is_simplified(), expected_simplified)
                html = self._render_html(invoice)
                self.assertIn('Tax Invoice', html)
                self.assertEqual('Simplified Tax Invoice' in html, expected_simplified)
                self.assertEqual('فاتورة ضريبية مبسطة' in html, expected_simplified)
