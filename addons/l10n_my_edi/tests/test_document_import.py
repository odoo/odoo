# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import etree

from odoo.tests import tagged
from odoo.tools import file_open

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class L10nMyEDITestDocumentImport(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('my')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].vat = 'C2584563200'
        cls.partner_a.l10n_my_edi_malaysian_tin = 'C2584563201'

    def _import_document(self, type_code='01', without=(), replace=('', '')):
        """ Upload a document of 2 chairs at 500.00 with 10% sales tax on the purchase journal.

        :param without: XPath of the elements to leave out of the document.
        :param replace: a text of the document and the one to put instead.
        """
        with file_open('l10n_my_edi/tests/received_documents/invoice.xml') as file:
            document = file.read().format(
                reference='IV1', type_code=type_code, supplier_tin='C2584563201', supplier_name='Supplier',
            )
        tree = etree.fromstring(document.replace(*replace).encode())
        for path in without:
            for element in tree.xpath(path):
                element.getparent().remove(element)
        attachment = self.env['ir.attachment'].create({'name': 'IV1.xml', 'raw': etree.tostring(tree)})
        return self.company_data['default_journal_purchase']._create_document_from_attachment(attachment.ids)

    def test_import_taxes(self):
        """ MyInvois only requires the taxes of a line in its own TaxTotal, where the rate may be missing. """
        classified_category = '//*[local-name()="ClassifiedTaxCategory"]'
        document_rate = '/*/*[local-name()="TaxTotal"]//*[local-name()="Percent"]'
        tax_10 = self.env['account.chart.template'].ref('l10n_my_tax_purchase_10')
        for without in ([], [classified_category], [classified_category, document_rate], ['//*[local-name()="Percent"]', classified_category]):
            with self.subTest(without=without):
                bill = self._import_document(without=without)
                self.assertRecordValues(bill.invoice_line_ids, [{'tax_ids': tax_10.ids, 'l10n_my_edi_classification_code': '022'}])
                self.assertRecordValues(bill, [{'partner_id': self.partner_a.id, 'amount_total': 1100.0}])

    def test_import_unknown_tax_rate(self):
        """ A missing rate is only rounded when it gives back the tax amount: the user is told about the other ones. """
        percent = '//*[local-name()="Percent"]'
        category = '//*[local-name()="ClassifiedTaxCategory"]'
        bill = self._import_document(without=[percent, category], replace=('100.00</cbc:TaxAmount>', '72.50</cbc:TaxAmount>'))
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertIn('7.25', ''.join(bill.message_ids.mapped('body')))

    def test_import_type(self):
        """ The credit notes of MyInvois are invoices with their own type code. """
        self.assertEqual(self._import_document(type_code='02').move_type, 'in_refund')
