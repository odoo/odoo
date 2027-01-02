<<<<<<< b2d91ae393ddf57ebb0acc9e6062cf581a35c983
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests.common import tagged
from odoo.addons.l10n_hu_edi.tests.common import L10nHuEdiTestCommon


@tagged('post_install_l10n', '-at_install', 'post_install')
class TestL10nHuEdiInvoiceReport(L10nHuEdiTestCommon):

    def _get_invoice_date_label(self, move):
        report_html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', move.ids)[0]
        labels = html.fromstring(report_html).xpath("//div[@name='invoice_date']/strong")
        self.assertEqual(len(labels), 1)
        return labels[0].text_content().strip()

    def test_invoice_report_invoice_date_label(self):
        """ account_debit_note puts its own label first in the invoice date block: the Hungarian
        report must not turn it into the label of every invoice. """
        invoice = self.create_invoice_simple()
        invoice.action_post()
        self.assertEqual(self._get_invoice_date_label(invoice), 'Invoice Date')

        credit_note = self.create_reversal(invoice)
        self.assertEqual(self._get_invoice_date_label(credit_note), 'Credit Note Date')

        refund = self.create_credit_note_simple()
        refund.action_post()
        self.assertEqual(self._get_invoice_date_label(refund), 'Invoice Date')

        self.env['account.debit.note'].with_context(active_ids=invoice.ids, active_model='account.move').create({
            'reason': 'Test debit note',
            'copy_lines': True,
        }).create_debit()
        debit_note = invoice.debit_note_ids
        if debit_note.state == 'draft':
            debit_note.action_post()
        self.assertEqual(self._get_invoice_date_label(debit_note), 'Debit Note Date')
||||||| 759e02af99868f9ed4bfa93d08ee7077173d92eb
=======
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests.common import tagged
from odoo.addons.l10n_hu_edi.tests.common import L10nHuEdiTestCommon


@tagged('post_install_l10n', '-at_install', 'post_install')
class L10nHuEdiTestInvoiceReport(L10nHuEdiTestCommon):

    def _render_invoice_report(self, invoice):
        report_html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0]
        return html.fromstring(report_html)

    @staticmethod
    def _get_texts(nodes):
        return [' '.join(node.text_content().split()) for node in nodes]

    def test_invoice_report_supplier_block_width(self):
        """ The supplier block is rendered inside the information block of web.address_layout,
        which is already a col-6: it must not be wrapped in another col-6. """
        invoice = self.create_invoice_simple()
        report = self._render_invoice_report(invoice)

        supplier_blocks = report.xpath("//div[@name='information_block']/div")
        self.assertEqual(len(supplier_blocks), 1)
        self.assertNotIn('col-6', supplier_blocks[0].get('class') or '')
        self.assertNotIn('float-start', supplier_blocks[0].find_class('company_address')[0].get('class'))

    def test_invoice_report_group_tax_id_labels(self):
        """ l10n_hu_group_vat is the tax number of the VAT group, the partner's own VAT
        is its group member tax number. """
        # The company belongs to another VAT group than the customer, so that the supplier and the
        # customer blocks cannot show each other's group number.
        self.company_data['company'].partner_id.l10n_hu_group_vat = '17781767-5-44'
        invoice = self.create_invoice_simple()
        invoice.partner_id = self.partner_group_company_1
        report = self._render_invoice_report(invoice)

        supplier_texts = self._get_texts(report.xpath("//div[@name='information_block']//li"))
        self.assertIn('Group Tax ID: 17781767-5-44', supplier_texts)
        self.assertIn('Group Member Tax ID: 27725414-2-13', supplier_texts)

        customer_texts = self._get_texts(report.xpath("//div[starts-with(@id, 'partner_vat_')]/../div"))
        self.assertIn('Group Member Tax ID: 10625790-4-44', customer_texts)
        self.assertIn('Group Tax ID: 17781774-5-44', customer_texts)
>>>>>>> 266af8f9bdb1c02c67f1a2cd41b9616a6326ee94
