from lxml import html

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestSaInvoiceReport(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sa')
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('ar_001')
        # The Saudi report is only used for companies with a VAT number
        cls.company_data['company'].write({
            'vat': '311111111111113',
            'l10n_gcc_dual_language_invoice': True,
        })

    def test_draft_invoice_title_in_second_language(self):
        """The title of a draft invoice is also printed in the second language."""
        for partner_lang, second_title_xpath in (
            ('en_US', "//span[normalize-space()='مسودة فاتورة']"),
            # Only the second title is right-to-left, so this does not match the main one
            ('ar_001', "//span[@dir='rtl'][normalize-space()='Draft Invoice']"),
        ):
            with self.subTest(partner_lang=partner_lang):
                self.partner_a.lang = partner_lang
                invoice = self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100])
                report = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0]
                self.assertTrue(html.fromstring(report).xpath(second_title_xpath))
