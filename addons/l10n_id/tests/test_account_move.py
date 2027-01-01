from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestAccountMove(AccountTestInvoicingCommon):
    """ Test the transaction code (kode transaksi) on invoices and credit notes """
    _test_user_groups = ('account.group_account_invoice',)

    @classmethod
    @AccountTestInvoicingCommon.setup_chart_template('id')
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_a.l10n_id_kode_transaksi = '04'
        cls.tourist = cls.env['res.partner'].create({
            'name': "Tourist",
            'country_id': cls.env.ref('base.jp').id,
            'l10n_id_buyer_document_type': 'Passport',
        })

    def test_kode_transaksi_from_partner(self):
        invoice = self._create_invoice(partner_id=self.partner_a)
        self.assertEqual(invoice.l10n_id_kode_transaksi, '04')

    def test_kode_transaksi_credit_note_from_reversed_invoice(self):
        """ A credit note takes the code of the invoice it reverses, not the partner's default. """
        invoice = self._create_invoice(partner_id=self.partner_a, l10n_id_kode_transaksi='02', post=True)
        credit_note = invoice._reverse_moves()
        self.assertEqual(credit_note.l10n_id_kode_transaksi, '02')

    def test_need_kode_transaksi(self):
        """ The code is only required on customer invoices and credit notes that have taxes. """
        taxed_invoice = self._create_invoice(partner_id=self.partner_a, invoice_line_ids=[
            self._prepare_invoice_line(price_unit=1000, tax_ids=self.tax_sale_a),
        ])
        untaxed_invoice = self._create_invoice(partner_id=self.partner_a, invoice_line_ids=[
            self._prepare_invoice_line(price_unit=1000, tax_ids=False),
        ])
        taxed_credit_note = self._create_invoice(move_type='out_refund', partner_id=self.partner_a, invoice_line_ids=[
            self._prepare_invoice_line(price_unit=1000, tax_ids=self.tax_sale_a),
        ])
        taxed_bill = self._create_invoice(move_type='in_invoice', partner_id=self.partner_a, invoice_line_ids=[
            self._prepare_invoice_line(price_unit=1000, tax_ids=self.tax_purchase_a),
        ])
        self.assertTrue(taxed_invoice.l10n_id_need_kode_transaksi)
        self.assertFalse(untaxed_invoice.l10n_id_need_kode_transaksi)
        self.assertTrue(taxed_credit_note.l10n_id_need_kode_transaksi)
        self.assertFalse(taxed_bill.l10n_id_need_kode_transaksi)

    def _create_move_with_tax(self, move_type, partner, tax_xmlid):
        tax = self.env['account.chart.template'].ref(tax_xmlid)
        return self._create_invoice(move_type=move_type, partner_id=partner, invoice_line_ids=[
            self._prepare_invoice_line(price_unit=1000, tax_ids=tax),
        ])

    def test_kode_transaksi_bill_from_taxes(self):
        """ Bills get their code from the taxes like invoices, but without the rules that only apply to sales:
        the tourist would get 06 on a sale.
        """
        for tax_xmlid, expected_code in (
            ('tax_PT0', '07'),
            ('tax_PT2', '08'),
            ('tax_PT3', '01'),
            ('tax_PT4', '04'),
        ):
            with self.subTest(tax=tax_xmlid):
                bill = self._create_move_with_tax('in_invoice', self.tourist, tax_xmlid)
                self.assertEqual(bill.l10n_id_kode_transaksi, expected_code)

    def test_kode_transaksi_passport(self):
        """ A sale to a foreign partner identified by a passport gets code 06. """
        invoice = self._create_move_with_tax('out_invoice', self.tourist, 'tax_ST4')
        self.assertEqual(invoice.l10n_id_kode_transaksi, '06')

    def test_kode_transaksi_export(self):
        """ Exports are reported through the export declaration, so they get no code. """
        invoice = self._create_move_with_tax('out_invoice', self.partner_a, 'tax_ST7')
        self.assertFalse(invoice.l10n_id_kode_transaksi)
        self.assertFalse(invoice.l10n_id_need_kode_transaksi)
