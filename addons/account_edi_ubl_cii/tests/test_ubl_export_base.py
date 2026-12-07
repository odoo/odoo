from odoo.addons.account_edi_ubl_cii.tests.common import TestUblCiiBECommon
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblExportBase(TestUblCiiBECommon):
    """ account.edi.ubl alone builds a complete UBL 2.1 document: a format inheriting from it
    needs no override to export its invoices and credit notes.
    """

    @classmethod
    def subfolders(cls):
        return 'ubl', None, 'be'

    def _assert_base_ubl_export(self, invoice, test_name):
        builder = self.env['account.edi.ubl']
        xml_content, errors = builder._export_invoice(invoice)
        self.assertFalse(errors)
        self.assertEqual(builder._export_invoice_filename(invoice), f"{invoice.name.replace('/', '_')}_ubl.xml")

        subfolder_format, _subfolder_document, subfolder_country = self.subfolders()
        subfolder_document = 'credit_note' if invoice.move_type in ('out_refund', 'in_refund') else 'invoice'
        self.assert_xml(xml_content, test_name, subfolder=f'export/{subfolder_format}/{subfolder_document}/{subfolder_country}')

    def test_invoice_foreign_currency(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            currency_id=self.setup_other_currency('USD'),
            invoice_date='2017-01-01',
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product, quantity=2.0, discount=10.0),
                self._prepare_invoice_line(product_id=product, name="Refunded item", price_unit=-50.0),
            ],
            post=True,
        )
        self._assert_base_ubl_export(invoice, 'test_invoice_foreign_currency')

    def test_credit_note(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            invoice_date='2017-01-01',
            post=True,
        )
        credit_note = invoice._reverse_moves([{'invoice_date': '2017-01-01', 'date': '2017-01-01'}], cancel=True)
        self._assert_base_ubl_export(credit_note, 'test_credit_note')
