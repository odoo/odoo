from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_si_edi_eslog.tests.test_eslog_common import TestL10nSiEslogCommon
from odoo.tests import tagged
from odoo.tools import misc

from lxml import etree


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSiEslogXsd(TestL10nSiEslogCommon, AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def test_export_invoice_from_account_edi_xsd_eslog_simple(self):
        """
        Test content of a generated basic invoice in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)

        invoice = self.create_move()
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_invoice_from_account_edi_xsd_eslog_taxes(self):
        """
        Test content of a generated invoice with multiple different taxes in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        taxes = [
            self.env['account.chart.template'].ref('gd_taxr_1'),
            self.env['account.chart.template'].ref('gd_taxr_2'),
            self.env['account.chart.template'].ref('gd_taxr_3'),
        ]

        invoice = self.create_move(taxes=taxes)
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_invoice_from_account_edi_xsd_eslog_discount(self):
        """
        Test content of a generated invoice with a discount in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)

        invoice = self.create_move(discount=[10.0])
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_invoice_from_account_edi_xsd_eslog_charge(self):
        """
        Test content of a generated invoice with a charge in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)

        invoice = self.create_move(discount=[-10.0])
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_invoice_from_account_edi_xsd_eslog_complex(self):
        """
        Test content of a generated complex invoice in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'default_code': 'PB',
            'lst_price': 200.0,
            'standard_price': 200.0,
        })
        invoice = self.create_move(
            products=[self.product_a, product_b],
            taxes=[
                self.env['account.chart.template'].ref('gd_taxr_1'),
                self.env['account.chart.template'].ref('gd_taxr_2'),
                self.env['account.chart.template'].ref('gd_taxr_3'),
            ],
            discount=[0.0, 10.0, 0.0, -10.0],
        )
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_invoice_from_account_edi_xsd_eslog_epd(self):
        if self.env['ir.module.module']._get('accountant').state != 'installed':
            self.skipTest("Accountant module is not installed")

        pay_terms = self.env['account.payment.term'].create({
            'name': '3% Before 15 Days',
            'note': 'Payment terms: 3% Before 15 Days',
            'early_discount': True,
            'discount_days': 15,
            'discount_percentage': 3.0,
            'early_pay_discount_computation': 'included',
            'line_ids': [Command.create({
                'value': 'percent',
                'value_amount': 100.0,
                'nb_days': 30,
            })],
        })
        partner = self.partner_a
        partner.property_payment_term_id = pay_terms.id
        partner.property_supplier_payment_term_id = pay_terms.id

        invoice = self.create_move()
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)

    def test_export_credit_note_from_account_edi_xsd_eslog(self):
        """
        Test content of a generated credit note in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        invoice = self.create_move(
            move_type='out_refund',
        )
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)
        xsd_schema_file_path = misc.file_path(f'addons/{self.test_module}/tests/xsd/eSLOG20_INVOIC_v200.xsd')
        xsd_root = etree.parse(xsd_schema_file_path)
        schema = etree.XMLSchema(xsd_root)
        xml_root = etree.fromstring(actual_content)
        schema.assertValid(xml_root)
