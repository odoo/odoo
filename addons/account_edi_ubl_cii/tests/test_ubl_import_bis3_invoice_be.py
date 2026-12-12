from unittest.mock import patch
from odoo import Command, fields

from freezegun import freeze_time
from lxml import etree

from odoo.tests import Form, tagged
from odoo.tools.misc import file_open

from odoo.addons.account_edi_ubl_cii.tests.common import TestUblBis3Common, TestUblCiiBECommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblImportBis3InvoiceBE(TestUblBis3Common, TestUblCiiBECommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice', subfolder_country

    @freeze_time('2020-01-01')
    def test_import_discount_per_line_price_on_big_quantity(self):
        tax_21 = self.percent_tax(21.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_discount_per_line_price_on_big_quantity',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 150.0,
                    'price_unit': 0.53073,
                    'discount': 11.996055747115609,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 200.0,
                    'price_unit': 0.6369,
                    'discount': 12.003454231433505,
                    'tax_ids': tax_21.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 182.15,
                    'amount_tax': 38.25,
                    'amount_total': 220.40,
                },
            ],
        )

    @freeze_time('2020-01-01')
    def test_import_unrounded_discount_then_edit(self):
        """ Test that editing a bill imported with a discount more precise than the
            decimal accuracy doesn't change its amounts
        """
        self.env.user.group_ids += self.env.ref('analytic.group_analytic_accounting')
        self.percent_tax(6.0, type_tax_use='purchase')
        analytic_plan = self.env['account.analytic.plan'].create({'name': 'Plan'})
        analytic_account = self.env['account.analytic.account'].create({'name': 'Account', 'plan_id': analytic_plan.id})

        invoice = self._import_invoice_as_attachment_on(test_name='test_import_unrounded_discount_edit')
        expected_amounts = [{'amount_untaxed': 2000.01, 'amount_tax': 120.0, 'amount_total': 2120.01}]
        self.assertRecordValues(invoice, expected_amounts)

        self.env.invalidate_all()
        with Form(invoice) as invoice_form:
            with invoice_form.invoice_line_ids.edit(0) as line_form:
                line_form.analytic_distribution = {str(analytic_account.id): 100}
        self.assertRecordValues(invoice, expected_amounts)

    @freeze_time('2020-01-01')
    def test_import_lot_of_decimals_in_quantities(self):
        tax_21 = self.percent_tax(21.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_lot_of_decimals_in_quantities',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 0.93,
                    'price_unit': 101.35,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 0.28,
                    'price_unit': 101.35,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 0.5,
                    'price_unit': 126.7,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 6.45,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 14.44,
                    'tax_ids': tax_21.ids,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 25.79,
                    'tax_ids': tax_21.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 233.34,
                    'amount_tax': 49.0,
                    'amount_total': 282.34,
                },
            ],
        )

    def test_generate_pdf_when_xml_does_not_provide_one(self):
        def _run_pdf_engine_without_processing(*args, **kwargs):
            return file_open(f'{self.test_module}/tests/test_files/import/bis3/invoice/be/test_import_invoice_auto_generate_pdf.pdf', 'rb').read()

        # Import the document that doesn't contain an embedded PDF
        with patch.object(self.env.registry['ir.actions.report'], '_run_pdf_engine_without_processing', _run_pdf_engine_without_processing):
            bill = self._import_invoice_as_attachment_on(
                test_name='test_import_without_embedded_attachment',
                journal=self.company_data["default_journal_purchase"].with_context(force_report_rendering=True),
            )

        self.assertTrue(bill)

        # Ensure the created move has 2 attachments: the original XML and a generated PDF
        self.assertTrue(bill.ubl_cii_xml_id)  # Original XML
        self.assertEqual(len(bill.attachment_ids), 1)  # Generated PDF
        self.assertTrue(any('pdf' in attachment.mimetype for attachment in bill.attachment_ids))

    @freeze_time('2020-01-01')
    def test_invoice_two_tax_subtotals_because_of_multi_currency(self):
        """ In PINT, when dealing with multi-currency invoice, there are 2 TaxSubtotal, one per currency. """
        tax_21 = self.percent_tax(21.0)
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_invoice_two_tax_subtotals_because_of_multi_currency',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 899.99,
                    'tax_ids': tax_21.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 899.99,
                    'amount_tax': 189.01,
                    'amount_total': 1089.0,
                },
            ],
        )

    def test_import_embedded_pdf(self):
        """
        Importing an xml with embedded pdf should correctly import the
        pdf in the newly created bill
        """
        journal = self.company_data['default_journal_purchase']
        xml_attachment = self._import_invoice_as_attachment(test_name='test_import_embedded_pdf')

        # Import the document manually
        created_moves = []
        move_create = self.env.registry['account.move'].create

        # patch used to retrieve all created documents
        def patched_create(self, vals_list):
            records = move_create(self, vals_list)
            created_moves.extend(records.ids)
            return records
        self.patch(self.env.registry['account.move'], 'create', patched_create)

        # Import the document manually
        journal.create_document_from_attachment(xml_attachment.id)

        self.assertEqual(len(created_moves), 1, "A single bill should be created")
        bill = self.env['account.move'].browse(created_moves)
        self.assertTrue(bill.message_main_attachment_id, "The Bill should have a main attachment")
        self.assertEqual(bill.message_main_attachment_id.mimetype, "application/pdf", "The main attachment should be a pdf")
        self.assertEqual(bill.message_main_attachment_id.res_id, bill.id, "The main attachment res_id should be the invoice id")
        self.assertEqual(len(bill.message_ids.mapped('attachment_ids')), 4, "All nested attachments should be attached to a chatter message")

        # Import the document via mail alias
        init_vals = {'move_type': 'in_invoice', 'journal_id': journal.id}
        email_raw = self._get_raw_mail_message_str(attachments=xml_attachment, email_to=journal.alias_id.display_name)
        created_moves = []
        bill = self.env['mail.thread'].message_process('account.move', email_raw, custom_values=init_vals)

        self.assertEqual(len(created_moves), 1, "A single bill should be created")
        self.assertTrue(bill.message_main_attachment_id, "The Bill should have a main attachment")
        self.assertEqual(bill.message_main_attachment_id.mimetype, "application/pdf", "The main attachment should be a pdf")
        self.assertEqual(bill.message_main_attachment_id.res_id, bill.id, "The main attachment res_id should be the invoice id")
        self.assertEqual(len(bill.message_ids.mapped('attachment_ids')), 4, "All nested attachments should be attached to a chatter message")

    def test_import_empty_embedded_document(self):
        """
        Importing an xml with an empty embedded document (self-closing EmbeddedDocumentBinaryObject) should skip it instead of failing the import
        """
        _filename, file_content = self._import_file_content('test_import_embedded_pdf', 'xml')
        xml_tree = etree.fromstring(file_content)

        # Keep a single additional document, without any content
        additional_doc, *other_docs = xml_tree.findall('./{*}AdditionalDocumentReference')
        for doc in other_docs:
            xml_tree.remove(doc)
        additional_doc.find('./{*}Attachment/{*}EmbeddedDocumentBinaryObject').text = None
        xml_attachment = self.env['ir.attachment'].create({
            'mimetype': 'application/xml',
            'name': 'test_invoice.xml',
            'raw': etree.tostring(xml_tree),
        })

        bill = self._import_invoice_as_attachment_on(attachment=xml_attachment)
        self.assertRecordValues(bill.invoice_line_ids, [{'quantity': 1.0, 'price_unit': 657.0}])
        self.assertFalse(bill.attachment_ids.filtered(lambda att: att.mimetype == 'application/pdf'))

    def test_import_credit_note_payment_due_date(self):
        """ Test that the due date are imported correctly from the credit note """
        credit_note = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_credit_note_payment_due_date',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertRecordValues(credit_note, [{
            'move_type': 'in_refund',
            'partner_id': self.partner_be.id,
            'invoice_date': fields.Date.from_string('2027-01-01'),
            'invoice_date_due': fields.Date.from_string('2027-01-31'),
        }])

    def test_import_document_charge_without_reason(self):
        """Document-level charge without a reason should get a default name."""
        _filename, file_content = self._import_file_content(
            'test_import_document_charge_tax_alignment',
            'xml',
        )
        xml_tree = self.with_applied_xpath(
            self.get_xml_tree_from_string(file_content),
            """
            <xpath expr="//*[local-name()='AllowanceChargeReason']" position="replace"/>
            """,
        )
        attachment = self.env['ir.attachment'].create({
            'name': 'test_import_document_charge_without_reason.xml',
            'raw': etree.tostring(xml_tree),
            'mimetype': 'application/xml',
        })
        bill = self._import_invoice_as_attachment_on(
            attachment=attachment,
        )
        self.assertIn('Charge', bill.invoice_line_ids.mapped('name'))
        self.assertTrue(
            all(bill.invoice_line_ids.mapped('name')),
            "All invoice lines should have a name",
        )

    def test_import_credit_note_billing_reference(self):
        credit_note = self._import_invoice_as_attachment_on(test_name='test_import_credit_note_billing_reference')
        self.assertRecordValues(credit_note, [{
            'move_type': 'in_refund',
            'reversed_entry_id': False,
            'delivery_date': fields.Date.from_string('2027-01-10'),
        }])
        self.assertIn(
            'The original invoice INV/2027/00001 could not be linked: no vendor bill with this reference was found.',
            str(credit_note.message_ids.mapped('body')),
        )

        bill = self._create_invoice(
            move_type='in_invoice',
            partner_id=self.partner_be.id,
            ref='INV/2027/00001',
            invoice_line_ids=[Command.create({'name': 'Product', 'price_unit': 100.0})],
            post=True,
        )
        credit_note = self._import_invoice_as_attachment_on(test_name='test_import_credit_note_billing_reference')
        self.assertEqual(credit_note.reversed_entry_id, bill)

        bill.copy({'ref': 'INV/2027/00001', 'invoice_date': bill.invoice_date}).action_post()
        credit_note = self._import_invoice_as_attachment_on(test_name='test_import_credit_note_billing_reference')
        self.assertFalse(credit_note.reversed_entry_id)
        self.assertIn(
            'The original invoice INV/2027/00001 could not be linked: several vendor bills have this reference.',
            str(credit_note.message_ids.mapped('body')),
        )

    def test_import_credit_note_without_delivery_date(self):
        _filename, file_content = self._import_file_content('test_import_credit_note_billing_reference', 'xml')
        xml_tree = self.with_applied_xpath(
            self.get_xml_tree_from_string(file_content),
            """
            <xpath expr="//*[local-name()='Delivery']" position="replace"/>
            """,
        )
        attachment = self.env['ir.attachment'].create({
            'name': 'test_import_credit_note_without_delivery_date.xml',
            'raw': etree.tostring(xml_tree),
            'mimetype': 'application/xml',
        })
        credit_note = self._import_invoice_as_attachment_on(attachment=attachment)
        self.assertFalse(credit_note.delivery_date)
