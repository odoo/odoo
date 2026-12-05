from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestBwAccountMove(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('bw')
    def setUpClass(cls):
        super().setUpClass()

    def test_invoice_title_posted(self):
        invoice = self._create_invoice_one_line(price_unit=100.0, partner_id=self.partner_a, post=True)
        self.assertEqual(invoice._get_base_document_title(), "Original Tax Invoice")

    def test_invoice_title_draft(self):
        invoice = self._create_invoice_one_line(price_unit=100.0, partner_id=self.partner_a)
        self.assertEqual(invoice._get_base_document_title(), "Tax Invoice")
        self.assertEqual(invoice._get_document_title(), "Draft Tax Invoice")

    def test_credit_note_title(self):
        credit_note = self._create_invoice_one_line(move_type='out_refund', price_unit=100.0, partner_id=self.partner_a, post=True)
        self.assertEqual(credit_note._get_base_document_title(), "Original Tax Credit Note")

    def test_invoice_title_debit_note(self):
        if 'debit_origin_id' not in self.env['account.move']._fields:
            self.skipTest("account_debit_note module not installed")
        invoice = self._create_invoice_one_line(price_unit=100.0, partner_id=self.partner_a, post=True)
        debit_note = invoice.copy({'debit_origin_id': invoice.id})
        self.assertEqual(debit_note._get_base_document_title(), "Debit Note")

    def test_self_billing_title(self):
        journal = self.company_data['default_journal_purchase']
        journal.is_self_billing = True
        bill = self._create_invoice_one_line(move_type='in_invoice', price_unit=100.0, partner_id=self.partner_a, journal_id=journal, post=True)
        self.assertEqual(bill._get_base_document_title(), "Recipient-Created Tax Invoice")

    def test_invoice_title_other_country(self):
        self.company_data['company'].account_fiscal_country_id = self.env.ref('base.us')
        invoice = self._create_invoice_one_line(price_unit=100.0, partner_id=self.partner_a, post=True)
        self.assertEqual(invoice._get_base_document_title(), "Invoice")
