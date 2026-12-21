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

        cls.invoice = cls._create_invoice(
            invoice_date='2026-08-01',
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

    def _get_report_text(self, move):
        html = self.env['ir.actions.report']._render_qweb_html('account.report_invoice_with_payments', move.ids)[0]
        return html2plaintext(html)

    def test_reversal_of_printed_on_pdf(self):
        """Linking the original invoice prints it on the PDF with the original/correct amounts.
        The reference typed by the user and the lines of the credit note are kept."""

        move_form = self._credit_note_form()
        move_form.ref = "Customer reference"
        with move_form.invoice_line_ids.new() as line:
            line.product_id = self.product_a
            line.price_unit = 1000.0
        move_form.reversed_entry_id = self.invoice
        credit_note = move_form.save()

        self.assertRecordValues(credit_note.invoice_line_ids, [{'product_id': self.product_a.id, 'price_unit': 1000.0}])
        self.assertRecordValues(credit_note, [{'reversed_entry_id': self.invoice.id, 'ref': "Customer reference"}])

        credit_note.action_post()
        text = self._get_report_text(credit_note)
        for value in (
            "Customer reference", f"Reversal of: {self.invoice.name}",
            "Original Amount", "2,500.00", "Correct Amount", "1,500.00",
        ):
            self.assertIn(value, text)

    def test_reversal_of_printed_once(self):
        """The invoice is not printed twice when the reference already contains it (Credit Note button)."""

        wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=self.invoice.ids,
        ).create({'journal_id': self.invoice.journal_id.id})
        wizard.refund_moves()

        self.assertEqual(self._get_report_text(wizard.new_move_ids).count(f"Reversal of: {self.invoice.name}"), 1)

    def test_reversal_of_cleared(self):
        """Changing the customer or the currency clears the link to the original invoice."""

        move_form = self._credit_note_form()
        move_form.reversed_entry_id = self.invoice
        move_form.partner_id = self.partner_b
        self.assertFalse(move_form.reversed_entry_id)

        move_form.partner_id = self.partner_a
        move_form.reversed_entry_id = self.invoice
        move_form.currency_id = self.setup_other_currency('EUR')
        self.assertFalse(move_form.reversed_entry_id)
