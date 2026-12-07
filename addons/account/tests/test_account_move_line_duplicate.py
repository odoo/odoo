# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon


@tagged('post_install', '-at_install')
class TestAccountMoveLineDuplicate(AccountTestInvoicingHttpCommon):
    """ Ctrl+D duplicates the current line of a journal entry / invoice. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref('analytic.group_analytic_accounting')
        plan = cls.env['account.analytic.plan'].create({'name': 'Departments'})
        cls.analytic_a = cls.env['account.analytic.account'].create({'name': 'Marketing', 'plan_id': plan.id})
        cls.analytic_b = cls.env['account.analytic.account'].create({'name': 'Sales', 'plan_id': plan.id})
        cls.distribution = {str(cls.analytic_a.id): 60.0, str(cls.analytic_b.id): 40.0}
        cls.other_currency = cls.setup_other_currency('EUR')
        cls.expense_account = cls.company_data['default_account_expense']
        cls.payable_account = cls.company_data['default_account_payable']

    def _create_entry(self, lines_vals):
        return self.env['account.move'].create({
            'move_type': 'entry',
            'journal_id': self.company_data['default_journal_misc'].id,
            'line_ids': [Command.create(vals) for vals in lines_vals],
        })

    def _create_bill(self, lines_vals, **vals):
        return self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2017-01-01',
            'invoice_line_ids': [Command.create(vals) for vals in lines_vals],
            **vals,
        })

    def _start_move_tour(self, move, tour):
        action = 'action_move_journal_line' if move.move_type == 'entry' else 'action_move_in_invoice_type'
        self.start_tour(f'/odoo/action-account.{action}/{move.id}', tour, login=self.env.user.login)

    def _sorted_lines(self, lines):
        return lines.sorted(lambda line: (line.sequence, line.id))

    def test_duplicate_entry_line(self):
        """ The copy is saved right below the original, with the same analytic distribution. """
        entry = self._create_entry([
            {'account_id': self.expense_account.id, 'name': 'Line A', 'debit': 1000.0},
            {'account_id': self.expense_account.id, 'name': 'Line B', 'debit': 200.0,
             'analytic_distribution': self.distribution},
            {'account_id': self.payable_account.id, 'partner_id': self.partner_a.id, 'name': 'Line C', 'credit': 1200.0},
        ])
        self._start_move_tour(entry, 'account_move_line_duplicate_entry')

        self.assertRecordValues(self._sorted_lines(entry.line_ids), [
            {'name': 'Line A', 'debit': 1000.0, 'credit': 0.0, 'analytic_distribution': False},
            {'name': 'Line B', 'debit': 200.0, 'credit': 0.0, 'analytic_distribution': self.distribution},
            {'name': 'Line B', 'debit': 50.0, 'credit': 0.0, 'analytic_distribution': self.distribution},
            {'name': 'Line C', 'debit': 0.0, 'credit': 1250.0, 'analytic_distribution': False},
        ])

    def test_duplicate_entry_line_with_tax(self):
        """ Tax lines stay at the end, the copy is saved right below the original. """
        entry = self._create_entry([
            {'account_id': self.expense_account.id, 'name': 'Taxed expense', 'debit': 1000.0,
             'tax_ids': [Command.set(self.tax_purchase_a.ids)]},
            {'account_id': self.payable_account.id, 'partner_id': self.partner_a.id, 'name': 'Payable',
             'credit': 1150.0},
        ])
        self._start_move_tour(entry, 'account_move_line_duplicate_entry_with_tax')

        self.assertRecordValues(self._sorted_lines(entry.line_ids), [
            {'name': 'Taxed expense', 'display_type': 'product', 'debit': 1000.0, 'tax_ids': self.tax_purchase_a.ids},
            {'name': 'Taxed expense', 'display_type': 'product', 'debit': 0.0, 'tax_ids': self.tax_purchase_a.ids},
            {'name': 'Payable', 'display_type': 'product', 'debit': 0.0, 'tax_ids': []},
            {'name': self.tax_purchase_a.name, 'display_type': 'tax', 'debit': 150.0, 'tax_ids': []},
        ])

    def test_duplicate_posted_entry_line(self):
        entry = self._create_entry([
            {'account_id': self.expense_account.id, 'name': 'Line A', 'debit': 100.0},
            {'account_id': self.payable_account.id, 'partner_id': self.partner_a.id, 'name': 'Line B', 'credit': 100.0},
        ])
        entry.action_post()
        self._start_move_tour(entry, 'account_move_line_duplicate_posted_entry')
        self.assertEqual(len(entry.line_ids), 2)

    def test_duplicate_bill_line(self):
        """ In a foreign currency bill with sections, the copy stays in its section with its taxes. """
        taxes = self.tax_purchase_a + self.tax_purchase_b
        bill = self._create_bill([
            {'display_type': 'line_section', 'name': 'Section 1', 'sequence': 10},
            {'name': 'Consulting', 'quantity': 5.0, 'price_unit': 800.0, 'sequence': 20,
             'tax_ids': [Command.set(taxes.ids)], 'analytic_distribution': self.distribution},
            {'display_type': 'line_section', 'name': 'Section 2', 'sequence': 30},
            {'name': 'Other', 'quantity': 1.0, 'price_unit': 100.0, 'sequence': 40},
        ], currency_id=self.other_currency.id)
        self._start_move_tour(bill, 'account_move_line_duplicate_bill')

        lines = bill.invoice_line_ids.sorted('sequence')
        self.assertEqual(lines.mapped('name'), ['Section 1', 'Consulting', 'Consulting', 'Section 2', 'Other'])
        self.assertRecordValues(lines[1:3], [
            {'quantity': 5.0, 'tax_ids': taxes.ids, 'analytic_distribution': self.distribution,
             'amount_currency': 4000.0, 'balance': 2000.0},
            {'quantity': 2.0, 'tax_ids': taxes.ids, 'analytic_distribution': self.distribution,
             'amount_currency': 1600.0, 'balance': 800.0},
        ])

    def test_duplicate_bill_line_not_duplicable(self):
        """ No duplication from the Journal Items tab of a bill, nor on a new empty line. """
        bill = self._create_bill([
            {'name': 'Consulting', 'quantity': 5.0, 'price_unit': 800.0,
             'tax_ids': [Command.set((self.tax_purchase_a + self.tax_purchase_b).ids)]},
        ])
        self._start_move_tour(bill, 'account_move_line_duplicate_bill_not_duplicable')

        self.assertEqual(bill.ref, 'BILL-REF')
        self.assertRecordValues(bill.invoice_line_ids, [{'name': 'Consulting', 'quantity': 5.0}])
