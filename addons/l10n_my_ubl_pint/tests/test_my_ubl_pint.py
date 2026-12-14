# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from freezegun import freeze_time

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tools import file_open
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestMyUBLPint(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('my')
    def setUpClass(cls):
        super().setUpClass()

        cls.other_currency = cls.setup_other_currency('EUR')

        # TIN number is required
        cls.company_data['company'].partner_id.write({
            'vat': 'C2584563200',
            'state_id': cls.env.ref('base.state_my_jhr').id,
            'street': 'that one street, 5',
            'city': 'Main city',
            'phone': '+60123456789',
            'peppol_eas': '0230',
            'peppol_endpoint': 'C2584563200',
        })
        cls.partner_a.write({
            'vat': 'C2584563201',
            'country_id': cls.env.ref('base.my').id,
            'state_id': cls.env.ref('base.state_my_jhr').id,
            'street': 'that other street, 3',
            'city': 'Main city',
            'phone': '+60123456786',
            'peppol_eas': '0230',
            'peppol_endpoint': 'C2584563201',
        })

        cls.fakenow = datetime(2024, 7, 15, 10, 00, 00)
        cls.startClassPatcher(freeze_time(cls.fakenow))

    def test_invoice_no_taxes(self):
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=[])
        invoice.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(invoice)
        self.assertFalse(errors)

        with file_open('l10n_my_ubl_pint/tests/expected_xmls/invoice_no_taxes.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_invoice_import(self):
        with file_open('l10n_my_ubl_pint/tests/expected_xmls/invoice_no_taxes.xml', 'rb') as f:
            xml_attachment = self.env['ir.attachment'].create({
                'mimetype': 'application/xml',
                'name': 'test_invoice.xml',
                'raw': f.read(),
            })

        imported_invoice = self.env['account.move'] \
            .with_context(default_move_type='out_invoice') \
            ._create_records_from_attachments(xml_attachment)

        self.assertEqual(imported_invoice.move_type, 'out_invoice')
        self.assertEqual(imported_invoice.partner_id, self.partner_a)
        self.assertEqual(imported_invoice.currency_id, self.company_data['currency'])
        self.assertEqual(
            imported_invoice.invoice_date.strftime("%Y-%m-%d"),
            "2019-01-01",
        )
        self.assertRecordValues(
            imported_invoice,
            [{
                'amount_untaxed': 1000.0,
                'amount_tax': 0.0,
                'amount_total': 1000.0,
            }],
        )

    def test_invoice_with_sst(self):
        invoice = self.init_invoice('out_invoice', taxes=self.company_data['default_tax_sale'], currency=self.other_currency, products=self.product_a)
        service_tax = self.env['account.chart.template'].ref('l10n_my_tax_sale_8_ot_group_h')

        invoice.write({
            'invoice_incoterm_id': self.env.ref('account.incoterm_CFR').id,
            'invoice_line_ids': [Command.create({'product_id': self.product_b.id, 'tax_ids': [Command.set(service_tax.ids)]})],
        })

        self.company_data['company'].write({
            'sst_registration_number': 'A01-2345-67891012',
            'ttx_registration_number': '123-4567-89012345',
        })
        self.partner_a.commercial_partner_id.sst_registration_number = 'A01-2345-67891013'

        invoice.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(invoice)
        self.assertFalse(errors)

        with file_open('l10n_my_ubl_pint/tests/expected_xmls/invoice_with_sst.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_credit_note_with_discount(self):
        self.company_data['company'].sst_registration_number = 'A01-2345-67891012'
        invoice = self.init_invoice('out_invoice', products=self.product_a)
        invoice.invoice_line_ids.discount = 10
        invoice.action_post()

        reversal = self.env['account.move.reversal'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'journal_id': invoice.journal_id.id,
        })
        credit_note = self.env['account.move'].browse(reversal.refund_moves()['res_id'])
        credit_note.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(credit_note)
        self.assertFalse(errors)

        with file_open('l10n_my_ubl_pint/tests/expected_xmls/credit_note_with_discount.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_invoice_foreign_parties(self):
        """ The SST ('NA' when not registered) and the supplier's TIN, whatever the parties' country, and nothing else:
        not the generic VAT/GST nodes, nor the 'TAX' node of Norwegian suppliers (NO-R-002).
        """
        self.company_data['company'].partner_id.write({
            'country_id': self.env.ref('base.no').id,
            'state_id': False,
            'vat': 'NO974760673MVA',
            'peppol_eas': '0192',
            'peppol_endpoint': '974760673',
        })
        self.partner_a.write({
            'country_id': self.env.ref('base.sg').id,
            'state_id': False,
            'vat': '197401143C',
            'peppol_eas': '0195',
            'peppol_endpoint': '197401143C',
        })
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=[])
        invoice.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(invoice)
        self.assertFalse(errors)

        with file_open('l10n_my_ubl_pint/tests/expected_xmls/invoice_foreign_parties.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_supplier_without_tin(self):
        """ The supplier's TIN is mandatory (ibr-04-my), and 'NA' is only allowed for the SST number. A '/' VAT is no VAT. """
        self.company_data['company'].partner_id.vat = '/'
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=[])
        invoice.action_post()

        _xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(invoice)
        self.assertEqual(errors, {"The TIN of company_1_data is missing: set it in its Tax ID [IBR-04-MY]."})

    def test_tax_without_sst_registration(self):
        """ Without SST registration, taxes are 'O' (outside of tax scope), which can't have a tax amount. """
        invoice = self.init_invoice('out_invoice', products=self.product_a)
        invoice.action_post()

        _xml, errors = self.env['account.edi.xml.pint_my']._export_invoice(invoice)
        self.assertEqual(errors, {(
            "If your business is registered for SST, please provide your registration number in your company details.\n"
            "Otherwise, you are not allowed to charge sales or services taxes in the e-Invoice."
        )})
