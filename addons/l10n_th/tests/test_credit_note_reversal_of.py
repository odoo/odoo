from odoo.tests import Form, tagged
from odoo.tools import html2plaintext

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nTHCreditNoteReversalOf(AccountTestInvoicingCommon):
    """Test the "Reversal of" field on standalone Thai customer credit notes."""

    @classmethod
    @AccountTestInvoicingCommon.setup_country('th')
    def setUpClass(cls):
        super().setUpClass()

        cls.other_currency = cls.setup_other_currency('USD')
        cls.other_sale_journal = cls.company_data['default_journal_sale'].copy({'name': "Other Sales", 'code': 'OSAL'})
        cls.invoice = cls._create_invoice(
            invoice_date='2026-08-01',
            journal_id=cls.other_sale_journal.id,
            currency_id=cls.other_currency.id,
            invoice_currency_rate=4.0,  # manual rate, the default one is 2.0
            invoice_cash_rounding_id=cls.cash_rounding_a.id,
            invoice_line_ids=[
                cls._prepare_invoice_line(product_id=cls.product_a, price_unit=1000.0, quantity=2.0),
                cls._prepare_invoice_line(product_id=cls.product_b, price_unit=500.0),
            ],
            post=True,
        )

    def _credit_note_form(self):
        move_form = Form(self.env['account.move'].with_context(default_move_type='out_refund'))
        move_form.partner_id = self.partner_a
        move_form.invoice_date = self.invoice.invoice_date
        return move_form

    def test_reversal_of_fills_credit_note(self):
        """Selecting the original invoice replaces the lines and sets the journal, currency, rate, cash rounding
        and reference, so the PDF shows the reference and the original/correct amounts."""

        move_form = self._credit_note_form()
        with move_form.invoice_line_ids.new() as line:
            line.name = "Manual line"
            line.price_unit = 50.0
        move_form.reversed_entry_id = self.invoice
        with move_form.invoice_line_ids.edit(0) as line:
            line.quantity = 1.0
        credit_note = move_form.save()

        self.assertRecordValues(credit_note.invoice_line_ids, [
            {'product_id': self.product_a.id, 'quantity': 1.0, 'price_unit': 1000.0, 'tax_ids': self.invoice.invoice_line_ids[0].tax_ids.ids},
            {'product_id': self.product_b.id, 'quantity': 1.0, 'price_unit': 500.0, 'tax_ids': self.invoice.invoice_line_ids[1].tax_ids.ids},
        ])
        self.assertRecordValues(credit_note, [{
            'reversed_entry_id': self.invoice.id,
            'journal_id': self.other_sale_journal.id,
            'currency_id': self.other_currency.id,
            'invoice_currency_rate': 4.0,
            'invoice_cash_rounding_id': self.cash_rounding_a.id,
            'amount_untaxed': 1500.0,
            'ref': f"Reversal of: {self.invoice.name}",
        }])

        credit_note.action_post()
        html = self.env['ir.actions.report']._render_qweb_html('account.report_invoice_with_payments', credit_note.ids)[0]
        text = html2plaintext(html)
        for value in (f"Reversal of: {self.invoice.name}", "Original Amount", "2,500.00", "Correct Amount", "1,000.00"):
            self.assertIn(value, text)

    def test_reversal_of_cleared_on_partner_change(self):
        """Changing the customer clears the link and the generated reference, a typed reference is kept."""

        move_form = self._credit_note_form()
        move_form.reversed_entry_id = self.invoice
        move_form.partner_id = self.partner_b
        self.assertFalse(move_form.reversed_entry_id)
        self.assertFalse(move_form.ref)
        self.assertEqual(len(move_form.invoice_line_ids), 2, "The copied lines are kept.")

        move_form.partner_id = self.partner_a
        move_form.reversed_entry_id = self.invoice
        move_form.ref = "Customer reference"
        move_form.reversed_entry_id = self.env['account.move']
        self.assertEqual(move_form.ref, "Customer reference")
