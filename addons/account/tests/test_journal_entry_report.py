from ast import literal_eval

from lxml import html

from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestJournalEntryReport(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.report = cls.env.ref('account.action_report_journal_entry')
        cls.entry = cls.env['account.move'].create({
            'move_type': 'entry',
            'ref': 'Accrual of the December rent',
            'journal_id': cls.company_data['default_journal_misc'].id,
            'line_ids': [
                Command.create({
                    'name': 'Rent',
                    'account_id': cls.company_data['default_account_expense'].id,
                    'debit': 1000.0,
                }),
                Command.create({
                    'name': 'Rent',
                    'account_id': cls.company_data['default_account_payable'].id,
                    'partner_id': cls.partner_a.id,
                    'credit': 1000.0,
                }),
            ],
        })

    def _render_html(self, records):
        return self.env['ir.actions.report']._render_qweb_html(self.report.report_name, records.ids)[0].decode()

    def test_print_menu(self):
        """ Journal entries are printed with the journal entry report: the invoice PDF refuses them. """
        invoice = self.init_invoice('out_invoice', products=self.product_a)
        moves = self.entry | invoice
        invoice_report = self.env.ref('account.account_invoices')
        self.assertEqual(moves.filtered_domain(literal_eval(self.report.domain)), self.entry)
        self.assertEqual(moves.filtered_domain(literal_eval(invoice_report.domain)), invoice)

    def test_render_draft_and_posted_entry(self):
        content = self._render_html(self.entry)
        self.assertIn('Accrual of the December rent', content)
        self.assertIn('Draft', content)
        self.entry.action_post()
        content = self._render_html(self.entry)
        self.assertIn('Posted', content)
        self.assertIn(self.entry.name, content)
        # The invoice report refuses journal entries in _pre_render_qweb_pdf, this one must not.
        self.assertTrue(self.env['ir.actions.report']._render_qweb_pdf(self.report.report_name, self.entry.ids)[0])

    def test_render_lines(self):
        rows = html.fromstring(self._render_html(self.entry)).xpath("//table[hasclass('o_main_table')]/tbody/tr")
        self.assertEqual([len(row.xpath('./td')) for row in rows], [5, 5])
        self.assertNotIn('Amount in Currency', self._render_html(self.entry))
        self.entry.line_ids.currency_id = self.setup_other_currency('EUR')
        self.assertIn('Amount in Currency', self._render_html(self.entry))

    def test_render_explanation(self):
        """ The explanation is made of the comments and notes of the chatter, not of the tracking messages. """
        self.assertNotIn('Explanation', self._render_html(self.entry))
        self.entry.message_post(body='Approved by the CFO, see the contract.', message_type='comment', subtype_xmlid='mail.mt_note')
        content = self._render_html(self.entry)
        self.assertIn('Explanation', content)
        self.assertIn('Approved by the CFO, see the contract.', content)
