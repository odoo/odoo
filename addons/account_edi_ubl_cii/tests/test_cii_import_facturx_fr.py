from odoo import fields
from odoo.addons.account_edi_ubl_cii.tests.common import TestCiiFacturXCommon, TestUblCiiFRCommon
from odoo.tests import tagged

from freezegun import freeze_time


@tagged('post_install_l10n', 'post_install', '-at_install')
class CiiImportFacturXFR(TestCiiFacturXCommon, TestUblCiiFRCommon):

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice', subfolder_country

    @classmethod
    def _create_partner_fr(cls, **kwargs):
        partner = super()._create_partner_fr(**kwargs)
        partner.write({'invoice_edi_format': 'facturx'})
        return partner

    def test_import_invoice_document_header_and_dates(self):
        """ Import the document level values: reference, origin, notes, payment reference, dates, the embedded PDF
        and the prepaid amount (only reported in the chatter).
        """
        tax_20 = self.percent_tax(20.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_document_header_and_dates',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 1000.0,
                    'tax_ids': tax_20.ids,
                },
                {
                    'quantity': 3.0,
                    'price_unit': 2000.0,
                    'tax_ids': tax_20.ids,
                },
            ],
        )

        self.assertRecordValues(
            invoice,
            [
                {
                    'ref': 'INV/2026/00001',
                    'invoice_origin': 'PO-2026-42',
                    'payment_reference': 'RF18539007547034',
                    'amount_untaxed': 7000.0,
                    'amount_tax': 1400.0,
                    'amount_total': 8400.0,
                    'invoice_date': fields.Date.from_string("2026-01-01"),
                    'invoice_date_due': fields.Date.from_string("2026-01-31"),
                    'delivery_date': fields.Date.from_string("2026-01-15"),
                },
            ],
        )
        # The notes are concatenated, prefixed by their subject code if any.
        self.assertEqual(str(invoice.narration), '<div><p>Thank you for your business.</p><p>AAB: No discount for early payment.</p></div>')

        # The embedded PDF is attached to the invoice, named after its 'filename' without the path nor the xml extension.
        pdf = self.env['ir.attachment'].search([
            ('res_model', '=', 'account.move'),
            ('res_id', '=', invoice.id),
            ('mimetype', '=', 'application/pdf'),
        ])
        self.assertRecordValues(pdf, [{'name': 'supplier_invoice.pdf'}])
        self.assertTrue(pdf.raw.content.startswith(b'%PDF-1.4'))
        self.assertEqual(invoice.message_main_attachment_id, pdf)

        # The prepaid amount is only logged.
        self.assertIn("A payment of", str(invoice.message_ids.mapped('body')))

    def test_import_invoice_eco_tax_and_discount(self):
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_auvibel = self.fixed_tax(2.0, name="AUVIBEL", include_base_amount=True)
        tax_bebat = self.fixed_tax(3.0, name="BEBAT", include_base_amount=True)
        tax_20 = self.percent_tax(20.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_eco_tax_and_discount',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1,
                    'price_unit': 99.0,
                    'tax_ids': (tax_recupel + tax_20).ids,
                    'discount': 0.0,
                    'price_subtotal': 99.0,
                },
                {
                    'quantity': 4.0,
                    'price_unit': 98.0,
                    'tax_ids': (tax_auvibel + tax_20).ids,
                    'discount': 25.0,
                    'price_subtotal': 294.0,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 97.0,
                    'tax_ids': (tax_bebat + tax_20).ids,
                    'discount': 0.0,
                    'price_subtotal': 97.0,
                },
            ],
        )

        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 490.0,
                    'amount_tax': 112.4,
                    'amount_total': 602.4,
                }
            ]
        )

    def test_import_invoice_product_uom_and_negative_qty(self):
        tax_20 = self.percent_tax(20.0)
        uom_unit = self.ref("uom.product_uom_unit")
        uom_dozen = self.ref("uom.product_uom_dozen")

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_product_uom_and_negative_qty',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 2,
                    'price_unit': 990.0,
                    'tax_ids': tax_20.ids,
                    'discount': 10.0,
                    'product_uom_id': uom_dozen,
                    'price_subtotal': 1782.0,
                },
                {
                    'quantity': 10.0,
                    'price_unit': 100.0,
                    'tax_ids': tax_20.ids,
                    'discount': 0.0,
                    'product_uom_id': uom_unit,
                    'price_subtotal': 1000.0,
                },
                {
                    'quantity': -1.0,
                    'price_unit': 100.0,
                    'tax_ids': tax_20.ids,
                    'discount': 0.0,
                    'product_uom_id': uom_unit,
                    'price_subtotal': -100.0,
                },
            ],
        )

    @freeze_time('2026-01-01')
    def test_import_cash_rounding_add_invoice_line(self):
        tax_20 = self.percent_tax(20.0)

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
                    'tax_ids': tax_20.ids,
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
                    'amount_tax': 180.0,
                    'amount_total': 1080.0,
                },
            ],
        )

    @freeze_time('2026-01-01')
    def test_import_cash_rounding_biggest_tax(self):
        tax_20 = self.percent_tax(20.0)

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_cash_rounding_biggest_tax',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 899.99,
                    'tax_ids': tax_20.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 899.99,
                    'amount_tax': 180.01,
                    'amount_total': 1080.0,
                },
            ],
        )

    def test_import_invoice_group_lines_by_tax(self):
        tax_10 = self.percent_tax(10.0, type_tax_use='purchase')
        tax_20 = self.percent_tax(20.0, type_tax_use='purchase')

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_invoice_group_lines_by_tax',
            journal=self.company_data['default_journal_purchase'],
        )

        expected_total_amounts = [{
            'amount_untaxed': 1900.0,
            'amount_tax': 320,
            'amount_total': 2220.00,
        }]
        expected_not_grouped_lines = [
            {
                'quantity': 1.0,
                'price_unit': 600.0,
                'tax_ids': tax_10.ids,
            },
            {
                'quantity': 1.0,
                'price_unit': 300.0,
                'tax_ids': tax_20.ids,
            },
            {
                'quantity': 2.0,
                'price_unit': 500.0,
                'tax_ids': tax_20.ids,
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
                'tax_ids': tax_10.ids,
            },
            {
                'quantity': 1.0,
                'price_unit': 1300.0,
                'tax_ids': tax_20.ids,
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
        self.percent_tax(21.0, type_tax_use='purchase')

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
