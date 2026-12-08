from unittest.mock import patch
from odoo import fields

from freezegun import freeze_time
from lxml import etree

from odoo.tests import Form, tagged

from odoo.addons.account_edi_ubl_cii.tests.common import TestUblBis3Common, TestUblCiiBECommon
from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import (
    PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS,
    PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_FIELDS,
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblImportBis3InvoiceBE(TestUblBis3Common, TestUblCiiBECommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice', subfolder_country

    # -------------------------------------------------------------------------
    # Amounts
    # -------------------------------------------------------------------------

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
        """ In PINT, when dealing with multi-currency invoice, there are 2 TaxSubtotal, one per currency.
        The tax amount of the document (189.01) differs from the computed one (189.00): the difference
        is put on the biggest tax, not on an extra line.
        """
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
    def test_import_cash_rounding_add_invoice_line(self):
        tax_21 = self.percent_tax(21.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_cash_rounding_add_invoice_line',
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
                {
                    'quantity': 1.0,
                    'price_unit': 0.01,
                    'tax_ids': [],
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 900.0,
                    'amount_tax': 189.0,
                    'amount_total': 1089.0,
                },
            ],
        )

    @freeze_time('2020-01-01')
    def test_import_payable_rounding_amount_not_being_cash_rounding(self):
        tax_21 = self.percent_tax(21.0)
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_payable_rounding_amount_not_being_cash_rounding',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {'price_unit': 100.025, 'tax_ids': tax_21.ids},
                {'price_unit': 100.025, 'tax_ids': tax_21.ids},
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 200.05,
                    'amount_tax': 42.01,
                    'amount_total': 242.06,
                },
            ],
        )

    # -------------------------------------------------------------------------
    # Group lines by tax
    # -------------------------------------------------------------------------

    def test_import_invoice_group_lines_by_tax(self):
        tax_6 = self.percent_tax(6.0, type_tax_use='purchase')
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_group_lines_by_tax',
            journal=self.company_data['default_journal_purchase'],
        )

        expected_total_amounts = [{
            'amount_untaxed': 1900.0,
            'amount_tax': 309,
            'amount_total': 2209.00,
        }]
        expected_not_grouped_lines = [
            {
                'quantity': 1.0,
                'price_unit': 600.0,
                'tax_ids': tax_6.ids,
            },
            {
                'quantity': 1.0,
                'price_unit': 300.0,
                'tax_ids': tax_21.ids,
            },
            {
                'quantity': 2.0,
                'price_unit': 500.0,
                'tax_ids': tax_21.ids,
            },
        ]
        self.assertRecordValues(invoice.invoice_line_ids, expected_not_grouped_lines)
        self.assertRecordValues(invoice, expected_total_amounts)

        # Group the lines.
        invoice.action_group_ungroup_lines_by_tax()
        expected_grouped_lines = [
            {
                'quantity': 1.0,
                'price_unit': 600.0,
                'tax_ids': tax_6.ids,
            },
            {
                'quantity': 1.0,
                'price_unit': 1300.0,
                'tax_ids': tax_21.ids,
            },
        ]
        self.assertRecordValues(invoice.invoice_line_ids, expected_grouped_lines)
        self.assertRecordValues(invoice, expected_total_amounts)

        # Post it to test the next invoice is automatically grouped by default.
        invoice.action_post()

        # Import a second invoice, should have lines grouped
        invoice2 = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_group_lines_by_tax',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertRecordValues(invoice2.invoice_line_ids, expected_grouped_lines)
        self.assertRecordValues(invoice2, expected_total_amounts)

        # Still we should be able to ungroup lines
        invoice2.action_group_ungroup_lines_by_tax()
        self.assertRecordValues(invoice2.invoice_line_ids, expected_not_grouped_lines)
        self.assertRecordValues(invoice2, expected_total_amounts)

    def test_import_invoice_group_lines_correct_tax_amount(self):
        self.percent_tax(21.0, type_tax_use='purchase')  # Create 21 % tax to make sure the import will find it

        # This invoice tax amount computation by odoo is 9.07 while in the XML, the amount is 9.06
        # The _correct_invoice_tax_amount method will update the tax amount to match the XML data
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_group_lines_correct_tax_amount',
            journal=self.company_data['default_journal_purchase'],
        )

        # Check that we don't go back to 9.07 after grouping lines
        self.assertEqual(invoice.amount_tax, 9.06)
        invoice.action_group_ungroup_lines_by_tax()
        self.assertEqual(invoice.amount_tax, 9.06)

    # -------------------------------------------------------------------------
    # Attachments
    # -------------------------------------------------------------------------

    def test_import_invoice_auto_generate_pdf(self):
        """ A PDF is generated for a bill whose XML doesn't embed one, unless disabled by the config parameter. """
        def _run_pdf_engine_without_processing(*args, **kwargs):
            _filename, file_content = self._import_file_content('test_import_invoice_auto_generate_pdf', 'pdf')
            return file_content

        def _set_pdf_param(value):
            self.env['ir.config_parameter'].sudo().set_bool(
                'account_edi_ubl_cii.disable_pdf_in_xml',
                value
            )
            self.env['ir.config_parameter'].flush_model()

        def _import_and_assert(should_generate_pdf):
            # Import the document that doesn't contain an embedded PDF
            with patch.object(self.env.registry['ir.actions.report'], '_run_pdf_engine_without_processing', _run_pdf_engine_without_processing):
                bill = self._import_invoice_as_attachment_on(
                    test_name='test_import_invoice_auto_generate_pdf',
                    journal=self.company_data["default_journal_purchase"].with_context(force_report_rendering=True),
                )

            self.assertTrue(bill.ubl_cii_xml_file)  # Original XML
            self.assertEqual(len(bill.attachment_ids), int(should_generate_pdf))  # Generated PDF
            if should_generate_pdf:
                self.assertEqual(bill.attachment_ids.mimetype, 'application/pdf')

        # Default behaviour -> Creates PDF
        _import_and_assert(True)

        # Unabled conf -> No PDF
        _set_pdf_param(True)
        _import_and_assert(False)

        # Return default behaviour
        _set_pdf_param(False)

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

    # -------------------------------------------------------------------------
    # Header
    # -------------------------------------------------------------------------

    def test_import_credit_note_payment_due_date(self):
        """ Test that the due date are imported correctly from the credit note """
        credit_note = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_credit_note_payment_due_date',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertRecordValues(credit_note, [{
            'move_type': 'in_refund',
            'partner_id': self.partner_be.id,
            'ref': 'CN/2027/00001',
            'invoice_date': fields.Date.from_string('2027-01-01'),
            'invoice_date_due': fields.Date.from_string('2027-01-31'),
        }])

    def test_import_invoice_header_fields(self):
        """ Test the values imported from the header of the document. """
        bill = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_invoice_header_fields',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertRecordValues(bill, [{
            'move_type': 'in_invoice',
            'partner_id': self.partner_be.id,
            'ref': 'INV/2027/00042',
            'invoice_date': fields.Date.from_string('2027-01-01'),
            # DueDate has precedence over PaymentMeans/PaymentDueDate.
            'invoice_date_due': fields.Date.from_string('2027-01-15'),
            'invoice_origin': 'PO/2027/0007',
            'payment_reference': '+++123/4567/89012+++',
            'delivery_date': fields.Date.from_string('2026-12-20'),
            'invoice_incoterm_id': self.env.ref('account.incoterm_EXW').id,
            'amount_total': 100.0,
        }])
        # The notes of the document and of its payment terms are concatenated (and escaped) in the narration.
        self.assertIn(
            '<p>First note</p><p>Second &amp; last note</p><p>Payment within 15 days</p>',
            str(bill.narration),
        )
        # The prepaid amount is only reported in the chatter.
        self.assertIn('A payment of', bill.message_ids[0].body)
        self.assertIn('40.00', bill.message_ids[0].body)

    def _create_peppol_optional_fields(self, move_fields, line_fields):
        for model, optional_fields in (('account.move', move_fields), ('account.move.line', line_fields)):
            model_id = self.env["ir.model"]._get_id(model)
            self.env["ir.model.fields"].create([
                {
                    "name": field_name,
                    "model": model,
                    "model_id": model_id,
                    "ttype": field_config['supported_types'][0],
                    "state": "manual",
                }
                for field_name, field_config in optional_fields.items()
            ])

    def test_import_invoice_optional_fields(self):
        self._create_peppol_optional_fields(PEPPOL_INVOICE_OPTIONAL_FIELDS, PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_optional_fields',
            journal=self.company_data['default_journal_purchase'],
        )

        self.assertRecordValues(invoice, [{
            'x_studio_peppol_tax_point_date': fields.Date.from_string('2026-02-28'),
            'x_studio_peppol_contract_document_reference_id': 'whatever_peppol_contract_document_reference_id',
            'x_studio_peppol_despatch_document_reference_id': 'whatever_peppol_despatch_document_reference_id',
            'x_studio_peppol_accounting_cost': '123',
            'x_studio_peppol_order_reference_id': 'whatever_peppol_order_reference_id',
            'x_studio_peppol_invoice_period_start_date': fields.Date.from_string('2026-02-27'),
            'x_studio_peppol_invoice_period_end_date': fields.Date.from_string('2026-02-28'),
            'x_studio_peppol_project_reference_id': 'whatever_project_reference_id',
        }])

        self.assertRecordValues(invoice.invoice_line_ids, [{
            'x_studio_peppol_order_line_reference_id': 'whatever_order_line_reference_id',
            'x_studio_peppol_buyers_item_id': 'whatever_buyers_item_id',
        }])

    def test_import_credit_note_with_optional_fields(self):
        self._create_peppol_optional_fields(PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS, PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_credit_note_optional_fields',
            journal=self.company_data['default_journal_purchase'],
        )

        self.assertRecordValues(invoice, [{
            'x_studio_peppol_tax_point_date': fields.Date.from_string('2026-02-28'),
            'x_studio_peppol_contract_document_reference_id': 'whatever_peppol_contract_document_reference_id',
            'x_studio_peppol_despatch_document_reference_id': 'whatever_peppol_despatch_document_reference_id',
            'x_studio_peppol_accounting_cost': '123',
            'x_studio_peppol_order_reference_id': 'whatever_peppol_order_reference_id',
            'x_studio_peppol_invoice_period_start_date': fields.Date.from_string('2026-02-27'),
            'x_studio_peppol_invoice_period_end_date': fields.Date.from_string('2026-02-28'),
        }])

        self.assertRecordValues(invoice.invoice_line_ids, [{
            'x_studio_peppol_order_line_reference_id': 'whatever_order_line_reference_id',
            'x_studio_peppol_buyers_item_id': 'whatever_buyers_item_id',
        }])

    # -------------------------------------------------------------------------
    # Lines
    # -------------------------------------------------------------------------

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

    @freeze_time('2020-01-01')
    def test_partial_import_account_and_analytic_distribution_invoice_predictive(self):
        self.ensure_installed('account_accountant')

        self.env.user.group_ids += self.env.ref('analytic.group_analytic_accounting')
        account = self.company_data['default_account_revenue'].copy(default={'name': "turlututu"})
        analytic_plan = self.env['account.analytic.plan'].create({'name': "Plan Test"})
        analytic_account = self.env['account.analytic.account'].create({
            'name': "turlututu",
            'plan_id': analytic_plan.id,
        })
        analytic_distribution = {str(analytic_account.id): 100.0}
        product = self._create_product(name='turlututu', barcode='12345678912345')

        # Invoice to train the prediction.
        # We also make an exact match with the name to ensure the prediction will
        # also retrieve the product.
        invoice = self._create_invoice_one_line(
            name="turlutututu",
            product_id=product,
            account_id=account.id,
            partner_id=self.partner_be,
        )
        invoice.invoice_line_ids.analytic_distribution = analytic_distribution
        invoice.action_post()

        # Check the prediction.
        self.env.flush_all()
        imported_invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_account_invoice_predictive',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(imported_invoice, [{'partner_id': self.partner_be.id}])
        self.assertRecordValues(imported_invoice.invoice_line_ids, [{
            'name': "turlutututu",
            'account_id': account.id,
            'product_id': product.id,
            'analytic_distribution': analytic_distribution,
        }])
