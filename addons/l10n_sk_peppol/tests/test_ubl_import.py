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
        cls.bill = cls._create_invoice(
            move_type='in_invoice',
            partner_id=cls.env['res.partner'].create({'name': 'SK Test Vendor', 'vat': 'SK2120046819'}).id,
            ref='FA2026001',
            invoice_date='2026-12-05',
            invoice_line_ids=[Command.create({'name': 'Office chairs', 'price_unit': 100.0, 'tax_ids': cls.tax_purchase_a.ids})],
            post=True,
        )

    def _import_credit_note(self, original_numbers):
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

    def test_import_credit_note_linked_to_bill(self):
        credit_note = self._import_credit_note(['FA2026001'])
        self.assertRecordValues(credit_note, [{'move_type': 'in_refund', 'ref': 'DOB2026001', 'reversed_entry_id': self.bill.id}])

        credit_note.action_post()
        self.assertEqual(self.bill.payment_state, 'reversed')

    def test_import_credit_note_not_linked(self):
        self.bill.copy({'ref': 'FA2026001', 'invoice_date': '2026-12-05'}).action_post()
        for original_numbers, message in (
            ([], "the file does not mention the original invoice"),
            (['FA2026001', 'FA2026002'], "the file mentions several original invoices (FA2026001, FA2026002)"),
            (['FA2026001'], "several posted bills of this vendor have the reference FA2026001"),
            (['FA2026002'], "no posted bill of this vendor has the reference FA2026002"),
        ):
            with self.subTest(original_numbers=original_numbers):
                credit_note = self._import_credit_note(original_numbers)
                self.assertFalse(credit_note.reversed_entry_id)
                self.assertIn(message, str(credit_note.message_ids.mapped('body')))
