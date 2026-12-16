from lxml import etree

from odoo import Command
from odoo.addons.account_edi_ubl_cii.tests.test_cii_import_facturx_fr import CiiImportFacturXFR
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestCiiImportFacturXFRRetrieveTax(CiiImportFacturXFR):

    def test_partial_import_tax_manual_tax_amounts(self):
        # Fail to retrieve the tax.
        tax_ids = self.env['account.tax'].search([('amount_type', '=', 'percent'), ('amount', '=', 20)])
        tax_ids.unlink()
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_manual_tax_amounts',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': [],
                },
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': [],
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 1000.0,
                    'amount_tax': 0.0,
                    'amount_total': 1000.0,
                },
            ],
        )

        # Lines are linked to a single tax, the tax amount has been fixed
        tax_20 = self.percent_tax(20.0)
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_manual_tax_amounts',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': tax_20.ids,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': tax_20.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 1000.0,
                    'amount_tax': 200.0,
                    'amount_total': 1200.0,
                },
            ],
        )

    def test_partial_import_tax_charge_to_fixed_tax(self):
        def assert_invoice_values(invoice):
            self.assertRecordValues(invoice.invoice_line_ids, [{
                'quantity': 5.0,
                'price_unit': 199.0,
                'discount': 0.0,
                'tax_ids': (tax_20 + created_tax).ids,
            }])
            self.assertRecordValues(invoice, [{
                'amount_untaxed': 995.0,
                'amount_tax': 205.0,
                'amount_total': 1200.0,
            }])

        tax_20 = self.percent_tax(20.0)

        # Ensure no fixed tax matching 'RECUPEL (1.00 €)' exists before import.
        fixed_tax_domain = [
            ('name', '=', 'RECUPEL (1.00 €)'),
            ('amount_type', '=', 'fixed'),
            ('amount', '=', 1.0),
            ('company_id', '=', self.company_data['company'].id),
        ]
        self.assertFalse(self.env['account.tax'].search(fixed_tax_domain))

        # Fail to retrieve the tax: a new fixed tax is auto-created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_charge_to_fixed_tax',
            journal=self.company_data['default_journal_sale'],
        )
        created_tax = self.env['account.tax'].search(fixed_tax_domain, limit=1)
        self.assertTrue(created_tax, "The import should have auto-created the fixed tax 'RECUPEL (1.00 €)'.")

        assert_invoice_values(invoice)

        # Successfully retrieve the already created fixed tax on re-import.
        # The cursor cache still holds the failed search: the tax must not be created twice.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_charge_to_fixed_tax',
            journal=self.company_data['default_journal_sale'],
        )
        assert_invoice_values(invoice)

    def test_import_bill_reverse_charge_tax_amount(self):
        """ Importing a vendor bill with a reverse charge tax keeps the computed tax amounts. """
        tax_rc = self.percent_tax(
            20.0,
            sequence=0,
            type_tax_use='purchase',
            invoice_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': -100.0}),
            ],
            refund_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': -100.0}),
            ],
        )

        _filename, file_content = self._import_file_content('test_partial_import_tax_manual_tax_amounts', 'xml')
        xml_tree = self.get_xml_tree_from_string(file_content)
        for category_code in xml_tree.iterfind('.//{*}CategoryCode'):
            category_code.text = 'AE'
        for total_tag in ('GrandTotalAmount', 'DuePayableAmount'):
            xml_tree.find(f'.//{{*}}{total_tag}').text = '1000.00'
        attachment = self.env['ir.attachment'].create({
            'name': 'test_import_bill_reverse_charge_tax_amount.xml',
            'raw': etree.tostring(xml_tree),
            'mimetype': 'application/xml',
        })
        bill = self._import_invoice_as_attachment_on(attachment=attachment)

        self.assertRecordValues(bill.line_ids.filtered('tax_line_id').sorted('balance'), [
            {'tax_line_id': tax_rc.id, 'balance': -200.0},
            {'tax_line_id': tax_rc.id, 'balance': 200.0},
        ])
