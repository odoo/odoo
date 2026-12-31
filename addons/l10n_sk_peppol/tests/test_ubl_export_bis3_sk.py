from lxml import etree

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblExportBis3SK(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sk')
    def setUpClass(cls):
        super().setUpClass()

    def test_tax_point_date(self):
        """ The taxable supply date is exported as the tax point date (BT-7). """
        invoice = self._create_invoice_one_line(product_id=self.product_a, taxable_supply_date='2026-12-15', post=True)
        xml_content, _errors = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)
        self.assertEqual(etree.fromstring(xml_content).findtext('./{*}TaxPointDate'), '2026-12-15')
