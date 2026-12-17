from odoo import Command
from odoo.tests import tagged
from odoo.tools import file_open

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSkPeppolUblImport(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sk')
    def setUpClass(cls):
        super().setUpClass()
        cls.vendor = cls.env['res.partner'].create({'name': 'SK Test Vendor', 'vat': 'SK2120046819'})

    def test_import_credit_note_linked_to_bill(self):
        bill = self._create_invoice(
            move_type='in_invoice',
            partner_id=self.vendor.id,
            ref='FA2026001',
            invoice_date='2026-12-05',
            invoice_line_ids=[Command.create({'name': 'Office chairs', 'price_unit': 100.0, 'tax_ids': self.tax_purchase_a.ids})],
        )
        bill.delivery_date = '2026-12-01'
        self.assertEqual(str(bill.taxable_supply_date), '2026-12-01')
        bill.action_post()

        with file_open('l10n_sk_peppol/tests/test_files/credit_note_billing_reference.xml', 'rb') as file:
            attachment = self.env['ir.attachment'].create({'name': 'credit_note.xml', 'raw': file.read()})
        credit_note = self.company_data['default_journal_purchase']._create_document_from_attachment(attachment.ids)
        self.assertRecordValues(credit_note, [{'move_type': 'in_refund', 'ref': 'DOB2026001', 'reversed_entry_id': bill.id}])

        credit_note.action_post()
        self.assertEqual(bill.payment_state, 'reversed')
