from lxml import html

from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestOmSimplifiedTaxInvoice(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('om')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].vat = 'OM1234567890'

    def test_om_simplified_tax_invoice_threshold(self):
        for price_unit, expected_simplified in ((499.999, True), (500.0, False)):
            with self.subTest(price_unit=price_unit):
                invoice = self._create_invoice_one_line(price_unit=price_unit, post=True)
                # Also with l10n_gcc_invoice installed, Oman keeps the standard layout
                self.assertEqual(invoice._get_name_invoice_report(), 'account.report_invoice_document')
                report = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0]
                text = ' '.join(html.fromstring(report).text_content().split())
                self.assertIn(f'Tax Invoice {invoice.name}', text)
                self.assertEqual(f'Simplified Tax Invoice {invoice.name}' in text, expected_simplified)
