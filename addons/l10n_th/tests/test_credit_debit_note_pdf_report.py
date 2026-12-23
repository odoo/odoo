from odoo.tests import tagged
from odoo.tools import html2plaintext
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nTHCreditDebitNotePDFReport(AccountTestInvoicingCommon):
    """Test the amounts displayed in Thailand credit note and debit note PDF reports."""

    @classmethod
    @AccountTestInvoicingCommon.setup_country('th')
    def setUpClass(cls):
        super().setUpClass()

        cls.invoice = cls._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[cls._prepare_invoice_line(1000)],
        )
        cls.IrActionsReport = cls.env['ir.actions.report']

    def _assert_report_contains(self, move, *expected_values):
        """Assert that the rendered report contains all expected values."""

        html = self.IrActionsReport._render_qweb_html('account.report_invoice_with_payments', move.ids)[0]
        text = html2plaintext(html)

        for value in expected_values:
            self.assertIn(value, text, f"Expected '{value}' to be present in the generated PDF report.")

    def _assert_report_not_contains(self, move, value):
        html = self.IrActionsReport._render_qweb_html('account.report_invoice_with_payments', move.ids)[0]
        self.assertNotIn(value, html2plaintext(html), f"Expected '{value}' to be absent from the generated PDF report.")

    def test_th_credit_note_pdf_report_amounts(self):
        """Ensure credit note reports display the correct original and corrected amounts."""

        credit_note_1 = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(100)],
        )

        self.assertEqual(
            tuple(a['amount'] for a in credit_note_1._l10n_th_get_credit_debit_note_amounts()),
            (1000.0, 900.0),
            "Unexpected amounts for the first credit note.",
        )

        credit_note_2 = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(200)],
        )

        self.assertEqual(
            tuple(a['amount'] for a in credit_note_2._l10n_th_get_credit_debit_note_amounts()),
            (900.0, 700.0),
            "Unexpected amounts for the second credit note.",
        )

        self._assert_report_contains(
            credit_note_1,
            "Original Amount",
            "Correct Amount",
            "1,000.00",
            "900.00",
        )

    def test_th_credit_note_pdf_report_tax_invoices(self):
        """Ensure credit note reports display the tax invoices of the invoice they correct."""

        self.env.company.l10n_th_is_vat_registered = True
        ChartTemplate = self.env['account.chart.template']
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[
                self._prepare_invoice_line(1000, tax_ids=ChartTemplate.ref('tax_output_vat')),
                self._prepare_invoice_line(1000, tax_ids=ChartTemplate.ref('tax_output_vat_service')),
            ],
        )
        self._register_payment(invoice, payment_date='2026-08-02')
        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=ChartTemplate.ref('tax_output_vat_service'))],
        )

        tax_invoices = invoice.l10n_th_tax_invoice_ids
        self.assertEqual(len(tax_invoices), 2, "Expected a tax invoice for the goods and a receipt for the service.")
        self.assertEqual(credit_note._l10n_th_get_credit_debit_note_tax_invoices(), tax_invoices)
        self._assert_report_contains(credit_note, "Tax Invoice Reference", *tax_invoices.mapped('tax_invoice_number'))

    def test_th_credit_note_of_partly_paid_invoice_pdf_report_tax_invoices(self):
        """Ensure a credit note of a partly paid invoice doesn't display its tax invoices."""

        self.env.company.l10n_th_is_vat_registered = True
        ChartTemplate = self.env['account.chart.template']
        goods_tax = ChartTemplate.ref('tax_output_vat')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[
                self._prepare_invoice_line(1000, tax_ids=goods_tax),
                self._prepare_invoice_line(1000, tax_ids=ChartTemplate.ref('tax_output_vat_service')),
            ],
        )
        self._register_payment(invoice, amount=535.0, payment_date='2026-08-02')
        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(500, tax_ids=goods_tax)],
        )

        self.assertEqual(len(invoice.l10n_th_tax_invoice_ids), 2, "Expected a tax invoice for the goods and a receipt for the paid part.")
        self.assertFalse(credit_note._l10n_th_get_credit_debit_note_tax_invoices())
        self._assert_report_not_contains(credit_note, "Tax Invoice Reference")

    def test_th_credit_note_of_invoice_paid_in_instalments_tax_invoices(self):
        """Ensure the rounding of the receipts (3 x 1248.33 for 3745) doesn't make a fully paid invoice look partly paid."""

        self.env.company.l10n_th_is_vat_registered = True
        ChartTemplate = self.env['account.chart.template']
        goods_tax = ChartTemplate.ref('tax_output_vat')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[
                self._prepare_invoice_line(8000, tax_ids=goods_tax),
                self._prepare_invoice_line(3500, tax_ids=ChartTemplate.ref('tax_output_vat_service')),
            ],
        )
        for amount in (4101.67, 4101.67, 4101.66):
            self._register_payment(invoice, amount=amount, payment_date='2026-08-02')
        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=goods_tax)],
        )

        self.assertEqual(len(invoice.l10n_th_tax_invoice_ids), 4, "Expected a tax invoice for the goods and a receipt per payment.")
        self.assertEqual(credit_note._l10n_th_get_credit_debit_note_tax_invoices(), invoice.l10n_th_tax_invoice_ids)

    def test_th_credit_note_pdf_report_later_tax_invoices(self):
        """Ensure credit note reports don't display tax invoices issued after the credit note."""

        self.env.company.l10n_th_is_vat_registered = True
        service_tax = self.env['account.chart.template'].ref('tax_output_vat_service')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[self._prepare_invoice_line(1000, tax_ids=service_tax)],
        )
        self._register_payment(invoice, payment_date='2026-08-10')
        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=service_tax)],
        )

        self.assertEqual(invoice.l10n_th_tax_invoice_ids.total_amount, invoice.amount_total, "Expected a receipt for the whole invoice.")
        self.assertFalse(credit_note._l10n_th_get_credit_debit_note_tax_invoices())
        self._assert_report_not_contains(credit_note, "Tax Invoice Reference")

    def test_th_credit_note_pdf_report_cancelled_tax_invoices(self):
        """Ensure credit note reports don't display cancelled tax invoices."""

        self.env.company.l10n_th_is_vat_registered = True
        service_tax = self.env['account.chart.template'].ref('tax_output_vat_service')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[self._prepare_invoice_line(1000, tax_ids=service_tax)],
        )
        self._register_payment(invoice, payment_date='2026-08-02')
        invoice.line_ids.remove_move_reconcile()
        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=service_tax)],
        )

        self.assertEqual(invoice.l10n_th_tax_invoice_ids.state, 'cancel', "Expected the receipt to be cancelled with its payment.")
        self.assertFalse(credit_note._l10n_th_get_credit_debit_note_tax_invoices())
        self._assert_report_not_contains(credit_note, "Tax Invoice Reference")

    def test_th_debit_note_pdf_report_amounts(self):
        """Ensure debit note reports display the correct original and corrected amounts."""

        if not self.env['ir.module.module'].search([
            ('name', '=', 'account_debit_note'),
            ('state', '=', 'installed'),
        ]):
            self.skipTest("This test requires the account_debit_note module.")

        debit_note_1 = self._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-04',
            post=True,
            debit_origin_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(100)],
        )

        self.assertEqual(
            tuple(a['amount'] for a in debit_note_1._l10n_th_get_credit_debit_note_amounts()),
            (1000.0, 1100.0),
            "Unexpected amounts for the first debit note.",
        )

        debit_note_2 = self._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-04',
            post=True,
            debit_origin_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(200)],
        )

        self.assertEqual(
            tuple(a['amount'] for a in debit_note_2._l10n_th_get_credit_debit_note_amounts()),
            (1100.0, 1300.0),
            "Unexpected amounts for the second debit note.",
        )

        self._assert_report_contains(
            debit_note_1,
            "Original Amount",
            "Correct Amount",
            "1,000.00",
            "1,100.00",
        )

    def test_th_debit_note_pdf_report_tax_invoices(self):
        """Ensure debit note reports and their own tax invoices display the tax invoices of the invoice they correct."""

        if not self.env['ir.module.module'].search([
            ('name', '=', 'account_debit_note'),
            ('state', '=', 'installed'),
        ]):
            self.skipTest("This test requires the account_debit_note module.")

        self.env.company.l10n_th_is_vat_registered = True
        goods_tax = self.env['account.chart.template'].ref('tax_output_vat')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[self._prepare_invoice_line(1000, tax_ids=goods_tax)],
        )
        debit_note = self._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-04',
            post=True,
            debit_origin_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=goods_tax)],
        )

        tax_invoice = invoice.l10n_th_tax_invoice_ids
        self.assertEqual(debit_note._l10n_th_get_credit_debit_note_tax_invoices(), tax_invoice)
        self._assert_report_contains(debit_note, "Tax Invoice Reference", tax_invoice.tax_invoice_number)
        html = self.IrActionsReport._render_qweb_html('l10n_th.report_tax_invoice', debit_note.l10n_th_tax_invoice_ids.ids)[0]
        self.assertIn(tax_invoice.tax_invoice_number, html2plaintext(html))

    def test_th_debit_note_pdf_report_later_tax_invoices(self):
        """Ensure debit note reports don't display tax invoices issued after the debit note."""

        if not self.env['ir.module.module'].search([
            ('name', '=', 'account_debit_note'),
            ('state', '=', 'installed'),
        ]):
            self.skipTest("This test requires the account_debit_note module.")

        self.env.company.l10n_th_is_vat_registered = True
        service_tax = self.env['account.chart.template'].ref('tax_output_vat_service')
        invoice = self._create_invoice(
            invoice_date='2026-08-01',
            post=True,
            invoice_line_ids=[self._prepare_invoice_line(1000, tax_ids=service_tax)],
        )
        debit_note = self._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-04',
            post=True,
            debit_origin_id=invoice.id,
            ref=invoice.name,
            invoice_line_ids=[self._prepare_invoice_line(100, tax_ids=service_tax)],
        )
        self._register_payment(invoice, payment_date='2026-08-10')

        self.assertTrue(invoice.l10n_th_tax_invoice_ids, "Expected a receipt for the payment.")
        self.assertFalse(debit_note._l10n_th_get_credit_debit_note_tax_invoices())
        self._assert_report_not_contains(debit_note, "Tax Invoice Reference")

    def test_th_mixed_credit_debit_note_pdf_report_amounts(self):
        """Ensure reports display the correct amounts when an invoice has both credit and debit notes."""

        if not self.env['ir.module.module'].search([
            ('name', '=', 'account_debit_note'),
            ('state', '=', 'installed'),
        ]):
            self.skipTest("This test requires the account_debit_note module.")

        credit_note = self._create_invoice(
            move_type='out_refund',
            invoice_date='2026-08-04',
            post=True,
            reversed_entry_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(100)],
        )

        debit_note = self._create_invoice(
            move_type='out_invoice',
            invoice_date='2026-08-04',
            post=True,
            debit_origin_id=self.invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(100)],
        )

        self.assertEqual(
            tuple(a['amount'] for a in credit_note._l10n_th_get_credit_debit_note_amounts()),
            (1000.0, 900.0),
            "Unexpected original or corrected amounts for the credit note when the invoice has both credit and debit notes.",
        )

        self.assertEqual(
            tuple(a['amount'] for a in debit_note._l10n_th_get_credit_debit_note_amounts()),
            (1000.0, 1100.0),
            "Unexpected original or corrected amounts for the debit note when the invoice has both credit and debit notes.",
        )

        self._assert_report_contains(
            credit_note,
            "Original Amount",
            "Correct Amount",
            "1,000.00",
            "900.00",
        )

        self._assert_report_contains(
            debit_note,
            "Original Amount",
            "Correct Amount",
            "1,000.00",
            "1,100.00",
        )

    def test_th_draft_credit_note_pdf_report_amounts(self):
        """Ensure a draft credit note reports display the correct original and corrected amounts."""

        credit_note_1 = self._create_invoice(
            move_type='out_refund',
            invoice_line_ids=[self._prepare_invoice_line(100)],
            invoice_date='2026-08-04',
            reversed_entry_id=self.invoice.id,
            post=True,
        )

        self.assertEqual(
            tuple(a['amount'] for a in credit_note_1._l10n_th_get_credit_debit_note_amounts()),
            (1000.0, 900.0),
            "Unexpected amounts for the first credit note.",
        )

        credit_note_2 = self._create_invoice(
            move_type='out_refund',
            invoice_line_ids=[self._prepare_invoice_line(200)],
            invoice_date='2026-08-04',
            name='/',
            reversed_entry_id=self.invoice.id,
        )

        self.assertEqual(
            tuple(a['amount'] for a in credit_note_2._l10n_th_get_credit_debit_note_amounts()),
            (900.0, 700.0),
            "Unexpected amounts for the second credit note.",
        )

        self._assert_report_contains(
            credit_note_1,
            "Original Amount",
            "Correct Amount",
            "1,000.00",
            "900.00",
        )
