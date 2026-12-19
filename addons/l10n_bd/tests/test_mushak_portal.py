from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestMushakPortal(AccountTestInvoicingHttpCommon):

    @classmethod
    @AccountTestInvoicingHttpCommon.setup_country('bd')
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls._create_new_portal_user()
        cls.portal_partner = cls.user_portal.partner_id

    def _create_posted_invoice(self, move_type='out_invoice'):
        invoice = self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': self.portal_partner.id,
            'invoice_line_ids': [Command.create({'name': "Product A", 'price_unit': 100.0})],
        })
        invoice.action_post()
        return invoice

    def _get_portal_report(self, invoice, query):
        self.authenticate(self.user_portal.login, self.user_portal.login)
        response = self.url_open(f'/my/invoices/{invoice.id}?{query}', allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_portal_shows_mushak_for_customer_invoices(self):
        invoice = self._create_posted_invoice()
        credit_note = self._create_posted_invoice(move_type='out_refund')
        self.assertIn("Mushak - 6.3", self._get_portal_report(invoice, 'report_type=html'))
        credit_note_html = self._get_portal_report(credit_note, 'report_type=html')
        self.assertNotIn("Mushak - 6.3", credit_note_html)
        self.assertIn(credit_note.name, credit_note_html)

    def test_portal_download_mushak(self):
        invoice = self._create_posted_invoice()
        self.assertFalse(invoice.invoice_pdf_report_file)
        self.assertIn("Mushak - 6.3", self._get_portal_report(invoice, 'report_type=pdf&download=True'))
