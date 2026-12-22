from copy import deepcopy

from lxml import etree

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

    def _create_bill(self):
        return self._create_invoice(
            move_type='in_invoice',
            partner_id=self.vendor.id,
            ref='FA2026001',
            invoice_date='2026-12-05',
            invoice_line_ids=[Command.create({'name': 'Office chairs', 'price_unit': 100.0, 'tax_ids': self.tax_purchase_a.ids})],
            post=True,
        )

    def _import_credit_note(self, original_numbers=('FA2026001',)):
        with file_open('l10n_sk_peppol/tests/test_files/credit_note_billing_reference.xml', 'rb') as file:
            tree = etree.fromstring(file.read())
        template = tree.find('{*}BillingReference')
        for number in original_numbers:
            reference = deepcopy(template)
            reference.find('.//{*}ID').text = number
            template.addprevious(reference)
        tree.remove(template)
        attachment = self.env['ir.attachment'].create({'name': 'credit_note.xml', 'raw': etree.tostring(tree)})
        return self.company_data['default_journal_purchase']._create_document_from_attachment(attachment.ids)

    def _assert_not_linked(self, credit_note, message):
        self.assertFalse(credit_note.reversed_entry_id)
        self.assertIn(message, str(credit_note.message_ids.mapped('body')))

    def test_import_credit_note_linked_to_bill(self):
        bill = self._create_bill()
        credit_note = self._import_credit_note()
        self.assertRecordValues(credit_note, [{'move_type': 'in_refund', 'ref': 'DOB2026001', 'reversed_entry_id': bill.id}])

        credit_note.action_post()
        self.assertEqual(bill.payment_state, 'reversed')

    def test_import_credit_note_not_linked(self):
        self._assert_not_linked(self._import_credit_note(), "no posted bill of this vendor has the reference FA2026001")

        self._create_bill()
        self._assert_not_linked(self._import_credit_note([]), "the file does not mention the original invoice")
        self._assert_not_linked(self._import_credit_note(['FA2026001', 'FA2026002']), "several original invoices (FA2026001, FA2026002)")

        self._create_bill()
        self._assert_not_linked(self._import_credit_note(), "several posted bills of this vendor have the reference FA2026001")
