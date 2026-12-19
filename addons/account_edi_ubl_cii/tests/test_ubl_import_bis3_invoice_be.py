from odoo import fields
from odoo.addons.account_edi_ubl_cii.tests.common import TestUblBis3Common, TestUblCiiBECommon
from odoo.tests import Form, tagged

from freezegun import freeze_time
from lxml import etree


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblImportBis3InvoiceBE(TestUblBis3Common, TestUblCiiBECommon):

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

    @freeze_time('2020-01-01')
    def test_amount_tax_consistent_with_amount_untaxed(self):
        """On round_globally (this test class's default company setting), a large enough
        invoice can make Odoo's natural recomputation of amount_tax drift from the file's
        declared TaxTotal by more than a few cents: amount_tax must still be reconciled
        with it, not left at its natural, never-corrected value.
        """
        for move_type, journal in (
            ('sale', self.company_data['default_journal_sale']),
            ('purchase', self.company_data['default_journal_purchase']),
        ):
            with self.subTest(move_type=move_type):
                self.percent_tax(21.0, type_tax_use=move_type)

                move = self._import_invoice_as_attachment_on(
                    test_name='test_amount_tax_consistent_with_amount_untaxed',
                    journal=journal,
                )

                self.assertRecordValues(
                    move,
                    [
                        {
                            'amount_untaxed': 11202.00,
                            'amount_tax': 2352.42,
                            'amount_total': 13554.42,
                        },
                    ],
                )

    @freeze_time('2020-01-01')
    def test_price_subtotal_consistent_with_amount_currency(self):
        """ On round_globally (this test class's default company setting), a line's
        displayed Subtotal (price_subtotal) must always match the amount actually posted
        to the ledger for that same line, in the document's own currency (amount_currency),
        even when the whole-invoice redistribution nudges some lines away from their
        naturally-rounded amount.
        """
        self.percent_tax(21.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_price_subtotal_balance_mismatch',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {'price_subtotal': 214.29, 'price_total': 259.29, 'amount_currency': -214.29},
                {'price_subtotal': 542.31, 'price_total': 656.19, 'amount_currency': -542.31},
                {'price_subtotal': 242.86, 'price_total': 293.86, 'amount_currency': -242.86},
                {'price_subtotal': 37.78, 'price_total': 45.71, 'amount_currency': -37.78},
                {'price_subtotal': 54.55, 'price_total': 66.0, 'amount_currency': -54.55},
                {'price_subtotal': 522.73, 'price_total': 632.5, 'amount_currency': -522.73},
                {'price_subtotal': 141.67, 'price_total': 171.42, 'amount_currency': -141.67},
                {'price_subtotal': 3549.98, 'price_total': 4295.49, 'amount_currency': -3549.98},
                {'price_subtotal': 3066.66, 'price_total': 3710.66, 'amount_currency': -3066.66},
                {'price_subtotal': 84.62, 'price_total': 102.39, 'amount_currency': -84.62},
                {'price_subtotal': 178.85, 'price_total': 216.41, 'amount_currency': -178.85},
                {'price_subtotal': 722.22, 'price_total': 873.89, 'amount_currency': -722.22},
                {'price_subtotal': 1011.11, 'price_total': 1223.44, 'amount_currency': -1011.11},
                {'price_subtotal': 314.29, 'price_total': 380.29, 'amount_currency': -314.29},
                {'price_subtotal': 3066.66, 'price_total': 3710.66, 'amount_currency': -3066.66},
                {'price_subtotal': 0.04, 'price_total': 0.04, 'amount_currency': -0.04},
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 13750.62,
                    'amount_tax': 2887.63,
                    'amount_total': 16638.25,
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
        move_id = self.env['mail.thread'].message_process('account.move', email_raw, custom_values=init_vals)
        bill = self.env['account.move'].browse(move_id)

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

    def test_import_tax_split_allowance(self):
        """Ensure a net-zero charge and allowance do not reduce imported VAT when goods use a separate tax at the same rate."""
        service_tax = self.percent_tax(20, type_tax_use='purchase')
        goods_tax = service_tax.copy({'name': 'Goods 20%'})
        self.patch(
            self.env.registry['account.tax'],
            '_import_retrieve_tax',
            lambda _self, search_plan, company, tax_values_list: [
                tax_values.update(tax=goods_tax if tax_values.get('invoice_predictive') else service_tax)
                for tax_values in tax_values_list
            ],
        )
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_tax_split_allowance',
        )
        self.assertRecordValues(invoice.line_ids.filtered('tax_line_id'), [{
            'tax_line_id': goods_tax.id,
            'amount_currency': 7.16,
        }])
        self.assertRecordValues(invoice, [{
            'amount_untaxed': 35.79,
            'amount_tax': 7.16,
            'amount_total': 42.95,
        }])
