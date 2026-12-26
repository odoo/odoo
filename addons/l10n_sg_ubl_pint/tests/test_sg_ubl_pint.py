# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from freezegun import freeze_time

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tools import file_open
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestSgUBLPint(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sg')
    def setUpClass(cls):
        super().setUpClass()

        cls.other_currency = cls.setup_other_currency('EUR')

        # TIN number is required
        cls.company_data['company'].write({
            'vat': '197401143C',
            'l10n_sg_unique_entity_number': '201131415A',
            'street': 'Tyersall Avenue',
            'zip': '248048',
            'city': 'Central Singapore',
            'phone': '+65 9123 4567',
        })
        cls.partner_a.write({
            'vat': 'S16FC0121D',
            'l10n_sg_unique_entity_number': '301131415A',
            'country_id': cls.env.ref('base.sg').id,
            'street': 'that other street, 3',
            'zip': '248050',
            'city': 'East Singapore',
            'phone': '+65 9123 4589',
        })
        cls.tax_9 = cls.env['account.tax'].create({
            'name': '9% GST',
            'amount_type': 'percent',
            'amount': 9,
            'type_tax_use': 'sale',
            'country_id': cls.env.ref('base.sg').id,
            'ubl_cii_tax_category_code': 'SR',
        })
        cls.tax_0_zr = cls.env['account.tax'].create({
            'name': 'ZR 0%',
            'amount_type': 'percent',
            'amount': 0,
            'type_tax_use': 'sale',
            'country_id': cls.env.ref('base.sg').id,
            'ubl_cii_tax_category_code': 'ZR',
        })

        cls.fakenow = datetime(2024, 7, 15, 10, 00, 00)
        cls.startClassPatcher(freeze_time(cls.fakenow))

    def test_invoice(self):
        """ Invoice in EUR: the GST total in SGD and the totals in SGD as document references (BR-53-GST-SG). """
        invoice = self.init_invoice('out_invoice', currency=self.other_currency, products=self.product_a, taxes=self.tax_9)
        invoice.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_sg']._export_invoice(invoice)
        self.assertFalse(errors)

        with file_open('l10n_sg_ubl_pint/tests/expected_xmls/invoice.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_credit_note(self):
        """ Credit note in SGD, with a GST breakdown per category (SR and ZR) and a line discount as an allowance. """
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=self.tax_9)
        invoice.invoice_line_ids.discount = 10
        invoice.invoice_line_ids = [Command.create({
            'product_id': self.product_b.id,
            'price_unit': 500.0,
            'tax_ids': [Command.set(self.tax_0_zr.ids)],
        })]
        invoice.action_post()

        reversal = self.env['account.move.reversal'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'journal_id': invoice.journal_id.id,
            'date': invoice.invoice_date,
        })
        credit_note = self.env['account.move'].browse(reversal.refund_moves()['res_id'])
        credit_note.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_sg']._export_invoice(credit_note)
        self.assertFalse(errors)

        with file_open('l10n_sg_ubl_pint/tests/expected_xmls/credit_note.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

    def test_export_constraints_sg_tax_category(self):
        """ A tax without Singaporean GST category (BR-CL-17-GST-SG, BR-CL-18-GST-SG). """
        tax = self.tax_9.copy({'ubl_cii_tax_category_code': False})
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=tax)
        invoice.action_post()

        _actual_xml, errors = self.env['account.edi.xml.pint_sg']._export_invoice(invoice)
        self.assertEqual(errors, {
            "You must set a Singaporean tax category on each taxes of the invoice.",
        })

    def test_export_constraints_seller_address(self):
        """ A GST category SR without seller address line 1 and post code (BR-106-GST-SG). """
        self.company_data['company'].write({'street': False, 'zip': False})
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=self.tax_9)
        invoice.action_post()

        _actual_xml, errors = self.env['account.edi.xml.pint_sg']._export_invoice(invoice)
        self.assertEqual(errors, {
            "The field 'Street' is required on company_1_data.",
            "The field 'Zip' is required on company_1_data.",
        })
