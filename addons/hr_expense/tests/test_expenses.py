# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.base.tests.files import GIF_RAW
from odoo.addons.hr_expense.tests.common import TestExpenseCommon
from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('-at_install', 'post_install')
class TestExpenses(TestExpenseCommon):
    #############################################
    #  Test Expense flows
    #############################################
    _test_user_groups = None  # FIXME list needed groups

    def test_expense_main_flow(self):
        """
        Test the main flows of expense
        This includes:
            - Approval flows for expense paid by company and employee up to reconciliation
            - price_unit, total_amount_currency and quantity computation
            - Split payments into one payment per expense when paid by company
            - Override account on expense
            - Payment states and payment terms
            - Unlinking payments reverts to approved state
            - Cannot delete an analytic account if linked to an expense
        """

        self.expense_employee.user_partner_id.property_supplier_payment_term_id = self.env.ref('account.account_payment_term_30days')
        expenses_by_employee = self.create_expenses([
            {
                'name': 'Employee PA 2*800 + 15%',  # Taxes are included
                'employee_id': self.expense_employee.id,
                'account_id': self.expense_account.id,  # Test with a specific account override
                'product_id': self.product_a.id,
                'quantity': 2,
                'payment_mode': 'own_account',
                'company_id': self.company_data['company'].id,
                'date': '2021-10-14',
                'analytic_distribution': {self.analytic_account_1.id: 100},
            }, {
                'name': 'Employee PB 160 + 2*15%',  # Taxes are included
                'employee_id': self.expense_employee.id,
                'product_id': self.product_b.id,
                'payment_mode': 'own_account',
                'company_id': self.company_data['company'].id,
                'date': '2021-10-13',
                'analytic_distribution': {self.analytic_account_2.id: 100},
            },
        ])
        expenses_by_company = self.create_expenses([
            {
                'name': 'Company PC 1000 + 15%',  # Taxes are included
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'date': '2021-10-12',
                'payment_mode': 'company_account',
                'company_id': self.company_data['company'].id,
                'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            }, {
                'name': 'Company PB 160 + 2*15%',  # Taxes are included
                'employee_id': self.expense_employee.id,
                'product_id': self.product_b.id,
                'payment_mode': 'company_account',
                'company_id': self.company_data['company'].id,
                'date': '2021-10-11',
            },
        ])
        all_expenses = expenses_by_employee | expenses_by_company

        # Checking expense values at creation
        self.assertRecordValues(all_expenses, [
            {'name': 'Employee PA 2*800 + 15%', 'total_amount_currency': 1600.00, 'untaxed_amount_currency': 1391.30, 'price_unit':  800.00, 'tax_amount_currency': 208.70, 'state': 'draft'},
            {'name': 'Employee PB 160 + 2*15%', 'total_amount_currency':  160.00, 'untaxed_amount_currency':  123.08, 'price_unit':  160.00, 'tax_amount_currency':  36.92, 'state': 'draft'},
            {'name': 'Company PC 1000 + 15%',   'total_amount_currency': 1000.00, 'untaxed_amount_currency':  869.57, 'price_unit': 1000.00, 'tax_amount_currency': 130.43, 'state': 'draft'},
            {'name': 'Company PB 160 + 2*15%',  'total_amount_currency':  160.00, 'untaxed_amount_currency':  123.08, 'price_unit':  160.00, 'tax_amount_currency':  36.92, 'state': 'draft'},
        ])

        # Submitting properly change states
        all_expenses.action_submit()
        self.assertRecordValues(all_expenses, [
            {'state': 'submitted'},
            {'state': 'submitted'},
            {'state': 'submitted'},
            {'state': 'submitted'},
        ])

        # Approving properly change states & create moves & payments
        expenses_by_company.action_approve()
        # Approve separately expenses by employee to have a dedicated move for each expense
        expenses_by_employee[0].action_approve()
        expenses_by_employee[1].action_approve()
        self.assertRecordValues(all_expenses, [
            # As the payment is not done yet those are still in "posted"
            {'payment_mode': 'own_account',     'state': 'approved'},
            {'payment_mode': 'own_account',     'state': 'approved'},
            {'payment_mode': 'company_account', 'state': 'paid'},
            {'payment_mode': 'company_account', 'state': 'paid'},
        ])
        self.assertRecordValues(all_expenses.account_move_id, [{'state': 'draft'}] * 4)

        self.post_expenses(all_expenses)
        employee_partner_id = self.expense_user_employee.partner_id.id
        today = date.today()
        self.assertRecordValues(expenses_by_employee.account_move_id, [
            {'amount_total': 1600.00, 'ref': 'Employee PA 2*800 + 15%', 'state': 'posted', 'date': today, 'invoice_date': today, 'partner_id': employee_partner_id},
            {'amount_total':  160.00, 'ref': 'Employee PB 160 + 2*15%', 'state': 'posted', 'date': today, 'invoice_date': today, 'partner_id': employee_partner_id},
        ])

        self.assertRecordValues(expenses_by_company.account_move_id, [
            {'amount_total':  1000.00, 'ref': 'Company PC 1000 + 15%',  'state': 'posted', 'date': date(2021, 10, 12), 'invoice_date': False, 'partner_id': False},
            {'amount_total':   160.00, 'ref': 'Company PB 160 + 2*15%', 'state': 'posted', 'date': date(2021, 10, 11), 'invoice_date': False, 'partner_id': False},
        ])

        tax_account_id = self.company_data['default_account_tax_purchase'].id
        default_account_payable_id = self.company_data['default_account_payable'].id
        product_b_account_id = self.product_b.property_account_expense_id.id
        product_c_account_id = self.product_c.property_account_expense_id.id
        company_payment_account_id = self.outbound_payment_method_line.payment_account_id.id
        # One payment per expense
        self.assertRecordValues(all_expenses.account_move_id.line_ids.sorted(lambda line: (line.move_id, line)), [
            # own_account expense 1 move
            {'balance':  1391.30, 'account_id': self.expense_account.id,    'name': 'expense_employee: Employee PA 2*800 + 15%', 'date': today, 'invoice_date': today},
            {'balance':   208.70, 'account_id': tax_account_id,             'name': '15%',                                       'date': today, 'invoice_date': today},
            {'balance': -1600.00, 'account_id': default_account_payable_id, 'name': 'Employee PA 2*800 + 15%',                   'date': today, 'invoice_date': today},

            # own_account expense 2 move
            {'balance':   123.08, 'account_id': product_b_account_id,       'name': 'expense_employee: Employee PB 160 + 2*15%', 'date': today, 'invoice_date': today},
            {'balance':    18.46, 'account_id': tax_account_id,             'name': '15%',                                       'date': today, 'invoice_date': today},
            {'balance':    18.46, 'account_id': tax_account_id,             'name': '15% (copy)',                                'date': today, 'invoice_date': today},
            {'balance':  -160.00, 'account_id': default_account_payable_id, 'name': 'Employee PB 160 + 2*15%',                   'date': today, 'invoice_date': today},

            # company_account expense 1 move
            {'balance':   869.57, 'account_id': product_c_account_id,       'name': 'expense_employee: Company PC 1000 + 15%',   'date': date(2021, 10, 12), 'invoice_date': False},
            {'balance':   130.43, 'account_id': tax_account_id,             'name': '15%',                                       'date': date(2021, 10, 12), 'invoice_date': False},
            {'balance': -1000.00, 'account_id': company_payment_account_id, 'name': 'expense_employee: Company PC 1000 + 15%',   'date': date(2021, 10, 12), 'invoice_date': False},

            # company_account expense 2 move
            {'balance':  123.08, 'account_id': product_b_account_id,        'name': 'expense_employee: Company PB 160 + 2*15%',  'date': date(2021, 10, 11), 'invoice_date': False},
            {'balance':   18.46, 'account_id': tax_account_id,              'name': '15%',                                       'date': date(2021, 10, 11), 'invoice_date': False},
            {'balance':   18.46, 'account_id': tax_account_id,              'name': '15% (copy)',                                'date': date(2021, 10, 11), 'invoice_date': False},
            {'balance': -160.00, 'account_id': company_payment_account_id,  'name': 'expense_employee: Company PB 160 + 2*15%',  'date': date(2021, 10, 11), 'invoice_date': False},

        ])

        # Check lines partners:
        self.assertRecordValues(expenses_by_employee.account_move_id.line_ids, [
            # If the test fails, it is probably because the partner is the company's partner instead of the employee's one
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
            {'partner_id': employee_partner_id},
        ])

        in_payment_state = expenses_by_employee.account_move_id._get_invoice_in_payment_state()
        first_expense_by_employee = expenses_by_employee[0]
        first_expense_by_company = expenses_by_company[0]

        # Own_account partial payment
        payment_1 = self.get_new_payment(first_expense_by_employee, 1000.0)
        liquidity_lines1 = payment_1._seek_for_lines()[0]
        self.assertEqual(first_expense_by_employee.state, in_payment_state)

        # own_account remaining payment
        payment_2 = self.get_new_payment(first_expense_by_employee, 600.0)
        liquidity_lines2 = payment_2._seek_for_lines()[0]
        self.assertEqual(first_expense_by_employee.state, in_payment_state)

        # Reconciling own_account
        statement_line = self.env['account.bank.statement.line'].create({
            'journal_id': self.company_data['default_journal_bank'].id,
            'payment_ref': 'pay_ref',
            'amount': -1600.0,
            'partner_id': self.expense_employee.work_contact_id.id,
        })

        # Reconcile without the bank reconciliation widget since the widget is in enterprise.
        _trash, st_suspense_lines, _trash = statement_line.with_context(skip_account_move_synchronization=True)._seek_for_lines()
        st_suspense_lines.account_id = liquidity_lines1.account_id
        (st_suspense_lines + liquidity_lines1 + liquidity_lines2).reconcile()
        self.assertEqual(first_expense_by_employee.state, 'paid')

        # Trying to delete analytic accounts should be forbidden if linked to an expense
        with self.assertRaises(UserError):
            (self.analytic_account_1 | self.analytic_account_2).unlink()

        # Unlinking moves
        (payment_1 | payment_2).action_draft()
        (payment_1 | payment_2).move_id.line_ids.remove_move_reconcile()
        self.assertEqual(first_expense_by_employee.state, 'approved')
        expenses_by_employee.account_move_id.button_draft()
        expenses_by_employee.account_move_id.unlink()
        self.assertFalse(expenses_by_employee.account_move_id)

        first_expense_by_company.account_move_id.origin_payment_id.unlink()
        self.assertFalse(first_expense_by_company.account_move_id)

        self.assertRecordValues(first_expense_by_employee | first_expense_by_company, [
            {'payment_mode': 'own_account',     'state': 'submitted'},
            {'payment_mode': 'company_account', 'state': 'submitted'},
        ])

        first_expense_by_employee.action_reset()
        self.assertEqual(first_expense_by_employee.state, 'draft')
        first_expense_by_employee.unlink()
        # Only possible if no expense linked to the account
        self.analytic_account_1.unlink()

    def test_expense_no_cost_product_zero_quantity(self):
        """ A zero quantity on a product without cost must not zero the receipt line """
        expense = self.create_expenses({
            'product_id': self.product_c.id,
            'quantity': 0,
            'total_amount_currency': 100.0,
            'tax_ids': [Command.clear()],
        })
        self.assertEqual(expense.price_unit, 100.0)

        expense.action_submit()
        expense.action_approve()
        self.post_expenses(expense)
        self.assertRecordValues(expense.account_move_id.invoice_line_ids, [
            {'quantity': 1.0, 'price_unit': 100.0, 'price_total': 100.0},
        ])
        self.assertEqual(expense.account_move_id.amount_total, 100.0)

    def test_expense_split_flow(self):
        """ Check Split Expense flow. """
        # Grant Analytic Accounting rights, to be able to modify analytic_distribution from the wizard
        self.env.user.group_ids += self.env.ref('analytic.group_analytic_accounting')

        expense = self.create_expenses({
            'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            'analytic_distribution': {self.analytic_account_1.id: 100}
        })

        wizard = self.env['hr.expense.split.wizard'].browse(expense.action_split_wizard()['res_id'])

        # Check default hr.expense.split values
        self.assertRecordValues(wizard.expense_split_line_ids, [
            {
                'name': expense.name,
                'wizard_id': wizard.id,
                'expense_id': expense.id,
                'product_id': expense.product_id.id,
                'tax_ids': expense.tax_ids.ids,
                'total_amount_currency': expense.total_amount_currency / 2,
                'tax_amount_currency': 65.22,
                'employee_id': expense.employee_id.id,
                'company_id': expense.company_id.id,
                'currency_id': expense.currency_id.id,
                'analytic_distribution': expense.analytic_distribution,
            }] * 2)
        self.assertRecordValues(wizard, [{'split_possible': True, 'total_amount_currency': expense.total_amount_currency}])

        with Form(wizard) as form:
            form.expense_split_line_ids.remove(index=0)
            self.assertEqual(form.split_possible, False)

            # Check removing tax_ids and analytic_distribution
            with form.expense_split_line_ids.edit(0) as line:
                line.total_amount_currency = 200.00
                line.tax_ids.clear()
                line.analytic_distribution = {}
                self.assertEqual(line.total_amount_currency, 200.00)
                self.assertEqual(line.tax_amount_currency, 0.00)
            self.assertEqual(form.split_possible, False)

            # This line should have the same tax_ids and analytic_distribution as original expense
            with form.expense_split_line_ids.new() as line:
                line.total_amount_currency = 300.00
                self.assertEqual(line.total_amount_currency, 300.00)
                self.assertEqual(line.tax_amount_currency, 39.13)
                self.assertDictEqual(line.analytic_distribution, expense.analytic_distribution)
            self.assertEqual(form.split_possible, False)
            self.assertEqual(form.total_amount_currency, 500.00)

            # Check adding tax_ids and setting analytic_distribution
            with form.expense_split_line_ids.new() as line:
                line.total_amount_currency = 500.00
                line.tax_ids.add(self.tax_purchase_b)
                line.analytic_distribution = {self.analytic_account_2.id: 100}
                self.assertEqual(line.total_amount_currency, 500.00)
                self.assertEqual(line.tax_amount_currency, 115.38)

        # Check wizard values
        self.assertRecordValues(wizard, [
            {'total_amount_currency': 1000.00, 'total_amount_currency_original': 1000.00, 'tax_amount_currency': 154.51, 'split_possible': True}
        ])

        wizard.action_split_expense()
        # Check that split resulted into expenses with correct values
        expenses_after_split = self.env['hr.expense'].search([('name', '=', expense.name)])
        self.assertRecordValues(expenses_after_split.sorted('total_amount_currency'), [
            {
                'name': expense.name,
                'employee_id': expense.employee_id.id,
                'product_id': expense.product_id.id,
                'total_amount_currency': 200.00,
                'tax_ids': [],
                'tax_amount_currency': 0.00,
                'untaxed_amount_currency': 200.00,
                'analytic_distribution': False,
                'split_expense_origin_id': expense.id,
            }, {
                'name': expense.name,
                'employee_id': expense.employee_id.id,
                'product_id': expense.product_id.id,
                'total_amount_currency': 300.00,
                'tax_ids': [self.tax_purchase_a.id],
                'tax_amount_currency': 39.13,
                'untaxed_amount_currency': 260.87,
                'analytic_distribution': {str(self.analytic_account_1.id): 100},
                'split_expense_origin_id': expense.id,
            }, {
                'name': expense.name,
                'employee_id': expense.employee_id.id,
                'product_id': expense.product_id.id,
                'total_amount_currency': 500.00,
                'tax_ids': [self.tax_purchase_a.id, self.tax_purchase_b.id],
                'tax_amount_currency': 115.38,
                'untaxed_amount_currency': 384.62,
                'analytic_distribution': {str(self.analytic_account_2.id): 100},
                'split_expense_origin_id': expense.id,
            }
        ])

    #############################################
    #  Test Multi-currency
    #############################################

    def test_expense_multi_currencies(self):
        """
        Checks that the currency rate is recomputed properly when the total in company currency is set to a new value
        """
        foreign_currency_1 = self.other_currency
        foreign_currency_2 = self.setup_other_currency('GBP', rounding=0.01, rates=([('2015-12-31', 1 / 1.52)]))
        foreign_sale_journal = self.company_data['default_journal_sale'].copy()
        foreign_sale_journal.currency_id = foreign_currency_2.id

        foreign_expense_1, foreign_expense_2, foreign_expense_3 = self.create_expenses([{
                'name': 'foreign_expense_1',
                'payment_mode': 'company_account',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'date': self.frozen_today,
                'company_id': self.company_data['company'].id,
                'currency_id': foreign_currency_1.id,  # rate is 1:2
                'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            },
            {
                'name': 'foreign_expense_2',
                'payment_mode': 'company_account',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'date': self.frozen_today,
                'company_id': self.company_data['company'].id,
                'currency_id': foreign_currency_2.id,  # rate is 1:1.52
                'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            },
            {
                'name': 'foreign_expense_3',
                'payment_mode': 'company_account',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'total_amount': 3000.00,
                'date': self.frozen_today,
                'company_id': self.company_data['company'].id,
                'currency_id': foreign_currency_2.id,  # default rate is 1:1.52, should be overridden to 1:3
                'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            },
        ]).sorted('name')
        all_expenses = foreign_expense_1 | foreign_expense_2 | foreign_expense_3
        self.assertRecordValues(all_expenses, [
            {'total_amount':  500.00, 'total_amount_currency': 1000.00, 'currency_rate': 0.50},
            {'total_amount': 1520.00, 'total_amount_currency': 1000.00, 'currency_rate': 1.52},
            {'total_amount': 3000.00, 'total_amount_currency': 1000.00, 'currency_rate': 3.00},
        ])

        # Manually changing rate on the two first expenses after creation to check they recompute properly
        # Back-end override
        foreign_expense_1.total_amount = 1000.00
        self.assertRecordValues(foreign_expense_1, [
            {'total_amount': 1000.00, 'total_amount_currency': 1000.00, 'currency_rate': 1.0},
        ])

        # Front-end override
        with Form(foreign_expense_2) as expense_form:
            expense_form.total_amount = 2000.00
        self.assertRecordValues(foreign_expense_2, [
            {'total_amount': 2000.00, 'total_amount_currency': 1000.00, 'currency_rate': 2.0},
        ])

        # Move creation should not touch the rates anymore
        all_expenses.action_submit()
        all_expenses._do_approve()  # Skip duplicate wizard
        self.assertRecordValues(all_expenses.account_move_id.sorted('id'), [
            {'amount_total_in_currency_signed': 1000.00, 'amount_total_signed': 1000.00, 'currency_id': foreign_currency_1.id},
            {'amount_total_in_currency_signed': 1000.00, 'amount_total_signed': 2000.00, 'currency_id': foreign_currency_2.id},
            {'amount_total_in_currency_signed': 1000.00, 'amount_total_signed': 3000.00, 'currency_id': foreign_currency_2.id},
        ])
        self.assertRecordValues(all_expenses.account_move_id.origin_payment_id.sorted('id'), [
            {'amount': 1000.00, 'payment_type': 'outbound', 'currency_id': foreign_currency_1.id},
            {'amount': 1000.00, 'payment_type': 'outbound', 'currency_id': foreign_currency_2.id},
            {'amount': 1000.00, 'payment_type': 'outbound', 'currency_id': foreign_currency_2.id},
        ])

    def test_expense_multi_currencies_remove_taxes(self):
        """
        Check that removing the taxes of a saved expense in foreign currency keeps its total in company currency.
        """
        expense = self.create_expenses({
            'currency_id': self.other_currency.id,  # rate is 1:2
            'total_amount_currency': 1000.00,
            'date': self.frozen_today,
            'tax_ids': [Command.set(self.tax_purchase_a.ids)],
        })
        self.assertRecordValues(expense, [
            {'total_amount': 500.00, 'total_amount_currency': 1000.00, 'currency_rate': 0.50},
        ])

        with Form(expense) as expense_form:
            expense_form.tax_ids.clear()
        self.assertRecordValues(expense, [
            {'total_amount': 500.00, 'total_amount_currency': 1000.00, 'currency_rate': 0.50, 'tax_amount': 0.00},
        ])

    #############################################
    #  Test Corner Cases
    #############################################

    def test_expense_company_dates(self):
        expenses = self.create_expenses([
            {
                'name': 'Car Travel Expenses',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount': 350.00,
                'payment_mode': 'company_account',
                'date': '2024-01-01',
            },
            {
                'name': 'Lunch expense',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount': 90.00,
                'payment_mode': 'company_account',
                'date': '2024-01-12',
            },
        ]).sorted()  # By date desc

        expenses.action_submit()
        expenses.action_approve()

        move_twelve_january, move_first_january = expenses.account_move_id.sorted() # By date desc

        self.assertEqual(
            move_twelve_january.date,
            fields.Date.to_date('2024-01-12'),
            'move date should be the same as the expense date'
        )
        self.assertEqual(
            move_first_january.date,
            fields.Date.to_date('2024-01-01'),
            'move date should be the same as the expense date'
        )
        self.assertTrue(90 == move_twelve_january.amount_total == move_twelve_january.origin_payment_id.amount)
        self.assertTrue(350 == move_first_january.amount_total == move_first_january.origin_payment_id.amount)
        self.assertRecordValues(expenses, [
            {'date': fields.Date.from_string('2024-01-12'), 'total_amount':  90.00, 'state': 'paid'},
            {'date': fields.Date.from_string('2024-01-01'),'total_amount': 350.00, 'state': 'paid'},
        ])

    def test_corner_case_defaults_values_from_product(self):
        """ As soon as you set a product, the expense name, uom, taxes and account are set according to the product. """
        # Disable multi-uom
        self.env.ref('base.group_user').implied_ids -= self.env.ref('uom.group_uom')
        self.expense_user_employee.group_ids -= self.env.ref('uom.group_uom')

        # Use the expense employee
        Expense = self.env['hr.expense'].with_user(self.expense_user_employee)

        # Make sure the multi-uom is correctly disabled for the user creating the expense
        self.assertFalse(Expense.env.user.has_group('uom.group_uom'))

        # Use a product not using the default uom "Unit(s)"
        product = Expense.env.ref('hr_expense.expense_product_mileage')

        expense_form = Form(Expense)
        expense_form.product_id = product
        expense = expense_form.save()
        self.assertEqual(expense.name, product.display_name)
        self.assertEqual(expense.product_uom_id, product.uom_id)
        self.assertEqual(expense.tax_ids, product.supplier_taxes_id.filtered(lambda t: t.company_id == expense.company_id))
        self.assertEqual(expense.account_id, product._get_product_accounts()['expense'])

    def test_attachments_in_move_from_own_expense(self):
        """ Checks that journal entries created form expense reports paid by employee have a copy of the attachments in the expense. """
        expense = self.create_expenses({'name': 'Employee expense'})
        expense_2 = self.create_expenses({'name': 'Employee expense 2'})
        attachment = self.env['ir.attachment'].create({
            'raw': GIF_RAW,
            'name': 'file1.png',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        })
        attachment_2 = self.env['ir.attachment'].create({
            'raw': GIF_RAW,
            'name': 'file2.png',
            'res_model': 'hr.expense',
            'res_id': expense_2.id,
        })

        expense.message_main_attachment_id = attachment
        expense_2.message_main_attachment_id = attachment_2
        expenses = expense | expense_2

        expenses.action_submit()
        expenses._do_approve()  # Skip duplicate wizard

        self.assertRecordValues(expenses.account_move_id.attachment_ids.sorted('name'), [
            {
                'raw': GIF_RAW,
                'name': 'file1.png',
                'res_model': 'account.move',
                'res_id': expense.account_move_id.id,
            },
            {
                'raw': GIF_RAW,
                'name': 'file2.png',
                'res_model': 'account.move',
                'res_id': expense_2.account_move_id.id,
            }
        ])

    def test_attachments_in_move_from_company_expense(self):
        """ Checks that journal entries created form expense reports paid by company have a copy of the attachments in the expense. """
        expense = self.create_expenses({
            'name': 'Company expense',
            'payment_mode': 'company_account',
        })
        expense_2 = self.create_expenses({
            'name': 'Company expense 2',
            'payment_mode': 'company_account',
        })
        attachment = self.env['ir.attachment'].create({
            'raw': GIF_RAW,
            'name': 'file1.png',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        })
        attachment_2 = self.env['ir.attachment'].create({
            'raw': GIF_RAW,
            'name': 'file2.png',
            'res_model': 'hr.expense',
            'res_id': expense_2.id,
        })

        expense.message_main_attachment_id = attachment
        expense_2.message_main_attachment_id = attachment_2
        expenses = expense | expense_2

        expenses.action_submit()
        expenses._do_approve()  # Skip duplicate wizard

        expense_move = expense.account_move_id
        expense_2_move = expense_2.account_move_id
        self.assertRecordValues(expense_move.attachment_ids, [{
            'raw': GIF_RAW,
            'name': 'file1.png',
            'res_model': 'account.move',
            'res_id': expense_move.id
        }])

        self.assertRecordValues(expense_2_move.attachment_ids, [{
            'raw': GIF_RAW,
            'name': 'file2.png',
            'res_model': 'account.move',
            'res_id': expense_2_move.id
        }])

    def test_multiple_attachments_in_move_from_company_expense(self):
        """ Checks that all attachments from expense are copied to their journal entries. """
        expense = self.create_expenses({
            'name': 'Company expense',
            'payment_mode': 'company_account',
        })
        self.env['ir.attachment'].create([{
            'raw': b"R0lGODdhAQABAIAAAP///////ywAAAAAAQABAAACAkQBADs=",
            'name': f'file{i}.png',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        } for i in range(1, 3)])

        expense.action_submit()
        expense._do_approve()  # Skip duplicate wizard

        self.assertEqual(len(expense.account_move_id.attachment_ids), 2)

    def test_main_attachment_in_move_from_company_expense(self):
        """ Checks that the journal entry of an expense paid by company has the receipt as main attachment """
        expense_sheet = self.create_expenses({
            'name': 'Company expense',
            'payment_mode': 'company_account',
        })
        self.env['ir.attachment'].create({
            'name': 'receipt.txt',
            'raw': b'test',
            'res_model': 'hr.expense',
            'res_id': expense_sheet.id,
        })

        expense_sheet.action_submit()
        expense_sheet._do_approve()

        move = expense_sheet.account_move_id
        self.assertEqual(len(move.attachment_ids), 1)
        self.assertEqual(move.message_main_attachment_id, move.attachment_ids)

    def test_expense_payment_method(self):
        default_payment_method_line = self.company_data['default_journal_bank'].outbound_payment_method_line_ids[0]
        check_method = self.env['account.payment.method'].sudo().create({
            'name': 'Print checks',
            'code': 'check_printing_expense_test',
            'payment_type': 'outbound',
        })
        new_payment_method_line = self.env['account.payment.method.line'].create({
            'name': 'Check',
            'payment_method_id': check_method.id,
            'journal_id': self.company_data['default_journal_bank'].id,
            'payment_account_id': self.inbound_payment_method_line.payment_account_id.id,
        })

        expense = self.create_expenses({
            'payment_method_line_id': default_payment_method_line.id,
            'payment_mode': 'company_account',
        })

        self.assertRecordValues(expense, [{'payment_method_line_id': default_payment_method_line.id}])
        expense.payment_method_line_id = new_payment_method_line

        expense.action_submit()
        expense.action_approve()
        self.assertRecordValues(expense.account_move_id.origin_payment_id, [{'payment_method_line_id': new_payment_method_line.id}])

    @freeze_time('2024-01-01')
    def test_expense_vendor(self):
        """ This test will do a basic flow when a vendor is set on the expense """
        vendor_a = self.env['res.partner'].create({'name': 'Ruben'})
        expense = self.create_expenses({
            'payment_mode': 'company_account',
            'vendor_id': vendor_a.id,
        })
        expense.action_submit()
        expense.action_approve()

        self.assertEqual(vendor_a.id, expense.account_move_id.line_ids.partner_id.id)

    def test_payment_edit_fields(self):
        """ Test that some payment fields cannot be modified once linked with an expense """
        expense = self.create_expenses({
            'payment_mode': 'company_account',
            'total_amount_currency': 1000.00,
        })
        expense.action_submit()
        expense.action_approve()
        payment = expense.account_move_id.origin_payment_id

        with self.assertRaises(UserError, msg="Cannot edit payment amount after linking to an expense"):
            payment.write({'amount': 500})

        payment.write({'is_sent': True})

    def test_expense_paid_by_company_reset_and_refuse_delete_draft_payment(self):
        """ Resetting or refusing a company-paid expense whose payment was reset to draft must delete that payment with its
        entry, else the payment is left behind without entry nor expense, and confirming it books the expense twice
        """
        expense_to_reset = self.create_expenses({
            'name': 'Expense to reset',
            'payment_mode': 'company_account',
            'total_amount_currency': 100.0,
        })
        expense_to_refuse = self.create_expenses({
            'name': 'Expense to refuse',
            'payment_mode': 'company_account',
            'total_amount_currency': 200.0,
        })
        expenses = expense_to_reset | expense_to_refuse
        expenses.action_submit()
        expenses.action_approve()
        expenses.action_post()
        payments = expenses.account_move_id.origin_payment_id
        self.assertEqual(len(payments), 2)
        payments.action_draft()

        expense_to_reset.action_reset()
        expense_to_refuse._do_refuse('Wrong expense')
        self.assertRecordValues(expenses, [{'state': 'draft'}, {'state': 'refused'}])
        self.assertFalse(payments.exists(), "The draft payments should be deleted with their journal entry")

        # Posting the expense again creates a single payment
        expense_to_reset.action_submit()
        expense_to_reset.action_approve()
        expense_to_reset.action_post()
        self.assertEqual(self.env['account.payment'].search_count([('memo', 'in', expenses.mapped('name'))]), 1)

    def test_corner_case_expense_submitted_cannot_be_zero(self):
        """
        Test that the expenses are not submitted if the total amount is 0.0 nor able to be edited that way
        unless unlinking it from the expense.
        """
        expense = self.create_expenses({'total_amount': 0.0, 'total_amount_currency': 0.0})

        # CASE 1: FORBIDS Trying to submit an expense with a total_amount(_currency) of 0.0
        with self.assertRaises(UserError):
            expense.action_submit()

        # CASE 2: FORBIDS Trying to change the total_amount(_currency) to 0.0 when the expense is submitted to the manager
        expense.total_amount_currency = 1000
        expense.action_submit()
        with self.assertRaises(UserError):
            expense.total_amount_currency = 0.0
        with self.assertRaises(UserError):
            expense.total_amount = 0.0

        # CASE 3: FORBIDS Trying to change the total_amount(_currency) to 0.0 when the expense is approved
        expense.action_approve()
        with self.assertRaises(UserError):
            expense.total_amount_currency = 0.0
        with self.assertRaises(UserError):
            expense.total_amount = 0.0

        # CASE 4: FORBIDS Trying to change the total_amount(_currency) to 0.0 when the expense is posted and the account move created
        self.post_expenses(expense)
        with self.assertRaises(UserError):
            expense.total_amount_currency = 0.0
        with self.assertRaises(UserError):
            expense.total_amount = 0.0

        # CASE 5: ALLOWS Changing the total_amount(_currency) to 0.0 when the expense is reset to draft
        expense.account_move_id.button_draft()
        expense.account_move_id.unlink()
        expense.action_reset()
        expense.write({'total_amount_currency': 0.0, 'total_amount': 0.0})

        # CASE 6: FORBIDS Setting the amounts to 0 while submitting the expense
        expense.write({'total_amount_currency': 1000.0, 'total_amount': 1000.0})
        with self.assertRaises(UserError):
            expense.write({'total_amount_currency': 0.0, 'state': 'submitted'})
        with self.assertRaises(UserError):
            expense.write({'total_amount': 0.0, 'state': 'submitted'})

        # CASE 7: ALLOWS Setting the amounts to 0 while resetting the expense to draft
        expense.write({'total_amount_currency': 0.0, 'total_amount': 0.0, 'state': 'draft'})

    def test_expense_currency_rate_revert_without_saving(self):
        """
        Checks that the currency rate is not computed from an outdated company currency total when the foreign amount
        or the currency is changed back to its saved value before saving
        """
        foreign_currency_1 = self.other_currency  # rate is 1:2
        foreign_currency_2 = self.setup_other_currency('GBP', rounding=0.01, rates=([('2016-01-01', 1 / 1.52)]))
        expense, overridden_expense = self.env['hr.expense'].create([{
            'name': name,
            'employee_id': self.expense_employee.id,
            'product_id': self.product_c.id,
            'total_amount_currency': 1000.00,
            'date': self.frozen_today,
            'currency_id': foreign_currency_2.id,
            'tax_ids': [Command.clear()],
        } for name in ('Default rate', 'Overridden rate')])
        overridden_expense.total_amount = 3000.00
        self.assertRecordValues(expense | overridden_expense, [
            {'currency_rate': 1.52, 'total_amount': 1520.00},
            {'currency_rate': 3.00, 'total_amount': 3000.00},
        ])

        with Form(expense) as expense_form:
            expense_form.total_amount_currency = 900.00
            self.assertEqual(expense_form.total_amount, 1368.00)
            expense_form.total_amount_currency = 1000.00
            self.assertEqual(expense_form.currency_rate, 1.52)
            self.assertEqual(expense_form.total_amount, 1520.00)

            expense_form.currency_id = foreign_currency_1
            self.assertEqual(expense_form.total_amount, 500.00)
            expense_form.currency_id = foreign_currency_2
            self.assertEqual(expense_form.currency_rate, 1.52)
            self.assertEqual(expense_form.total_amount, 1520.00)

        # Going back to the saved values keeps the saved overridden rate
        with Form(overridden_expense) as expense_form:
            expense_form.total_amount_currency = 900.00
            self.assertEqual(expense_form.total_amount, 1368.00)
            expense_form.total_amount_currency = 1000.00
            self.assertEqual(expense_form.currency_rate, 3.00)
            self.assertEqual(expense_form.total_amount, 3000.00)

        self.assertRecordValues(expense | overridden_expense, [
            {'currency_rate': 1.52, 'total_amount_currency': 1000.00, 'total_amount': 1520.00},
            {'currency_rate': 3.00, 'total_amount_currency': 1000.00, 'total_amount': 3000.00},
        ])

    def test_foreign_currencies_total(self):
        """ Check that the dashboard computes amount properly in company currency """
        self.create_expenses([{
                'name': 'Company expense',
                'payment_mode': 'company_account',
                'total_amount_currency': 1000.00,
                'employee_id': self.expense_employee.id,
            },
            {
                'name': 'Employee expense',
                'payment_mode': 'own_account',
                'currency_id': self.other_currency.id,
                'total_amount_currency': 1000.00,
                'total_amount': 2000.00,
                'employee_id': self.expense_employee.id,
            },
        ])
        expense_data = self.env['hr.expense'].with_user(self.expense_user_employee).get_expense_dashboard()
        self.assertEqual(expense_data['draft']['amount'], 3000.00)

    def test_dashboard_waiting_reimbursement_posted_expense(self):
        """ Check that an employee-paid expense stays in the "Waiting Reimbursement"
            total once its move is posted, until the payment is actually made.
        """
        expense = self.create_expenses({
            'name': 'Employee expense',
            'payment_mode': 'own_account',
            'total_amount_currency': 1000.00,
            'employee_id': self.expense_employee.id,
        })
        expense.action_submit()
        expense.action_approve()
        self.post_expenses(expense)

        self.assertEqual(expense.state, 'approved')
        expense_data = self.env['hr.expense'].with_user(self.expense_user_employee).get_expense_dashboard()
        self.assertEqual(expense_data['to_pay']['amount'], 1000.00)

        self.get_new_payment(expense, 1000.00)

        self.assertIn(expense.state, ('in_payment', 'paid'))
        expense_data = self.env['hr.expense'].with_user(self.expense_user_employee).get_expense_dashboard()
        self.assertEqual(expense_data['to_pay']['amount'], 0.00)

    def test_update_expense_price_on_product_standard_price(self):
        """
        Tests that updating the standard price of a product will update all the un-submitted
        expenses using that product.
        """
        product = self.env['product.product'].create({
            'name': 'Product',
            'standard_price': 100.0,
        })
        expenses = expense_no_update, expense_update = self.create_expenses([
            {'name': name, 'product_id': product.id, 'total_amount': 100.0}
            for name in ('test no update', 'test update')
        ]).sorted('name')

        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit': 100.0, 'quantity': 1, 'total_amount': 100.0},
            {'name':    'test update', 'price_unit': 100.0, 'quantity': 1, 'total_amount': 100.0},
        ])
        expense_no_update.action_submit()  # No update when the expense is submitted

        product.standard_price = 200.0
        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit': 100.0, 'quantity': 1.0, 'total_amount': 100.0},
            {'name':    'test update', 'price_unit': 200.0, 'quantity': 1.0, 'total_amount': 200.0},  # total is updated
        ])

        expense_update.quantity = 5
        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit': 100.0, 'quantity': 1, 'total_amount':  100.0},
            {'name':    'test update', 'price_unit': 200.0, 'quantity': 5, 'total_amount': 1000.0},  # total is updated
        ])

        product.standard_price = 0.0
        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit':  100.0, 'quantity': 1, 'total_amount':  100.0},
            {'name':    'test update', 'price_unit': 1000.0, 'quantity': 1, 'total_amount': 1000.0},  # quantity & price_unit only are updated
        ])

        expense_update.action_submit()  # This expense should not be updated any more
        product.standard_price = 300.0
        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit':  100.0, 'quantity': 1, 'total_amount':  100.0},
            {'name':    'test update', 'price_unit': 1000.0, 'quantity': 1, 'total_amount': 1000.0},  # no update
        ])

    def test_expense_multi_company(self):
        main_company = self.company_data['company']
        other_company = self.company_data_2['company']
        self.expense_employee.sudo().company_id = other_company

        # The expense employee is able to create an expense for company_2.
        # product_a needs a standard_price in company_2
        self.product_a.with_context(allowed_company_ids=self.company_data_2['company'].ids).standard_price = 100

        Expense = self.env['hr.expense'].with_user(self.expense_user_employee).with_context(allowed_company_ids=other_company.ids)
        expense_approve = Expense.create([{
            'name': 'First Expense for employee',
            'employee_id': self.expense_employee.id,
            'date': '2016-01-01',
            'product_id': self.product_a.id,
            'quantity': 1200.0,
        }])
        expense_refuse = Expense.create([{
            'name': 'Second Expense for employee',
            'employee_id': self.expense_employee.id,
            'date': '2016-01-01',
            'product_id': self.product_a.id,
            'quantity': 1000.0,
        }])
        expenses = expense_approve | expense_refuse
        self.assertRecordValues(expenses, [
            {'company_id': self.company_data_2['company'].id},
            {'company_id': self.company_data_2['company'].id},
        ])

        # The expense employee is able to submit the expense.
        expenses.with_user(self.expense_user_employee).action_submit()

        # An expense manager is not able to approve nor refuse without access to company_2.
        with self.assertRaises(UserError):
            expense_approve \
                .with_user(self.expense_user_manager) \
                .with_context(allowed_company_ids=main_company.ids, company_id=main_company.id) \
                .action_approve()

        with self.assertRaises(UserError):
            expense_refuse \
                .with_user(self.expense_user_manager) \
                .with_context(allowed_company_ids=main_company.ids) \
                ._do_refuse('failed')

        # An expense manager is able to approve/refuse with access to company_2.
        expense_approve \
            .with_user(self.expense_user_manager) \
            .with_context(allowed_company_ids=other_company.ids) \
            .action_approve()
        expense_refuse \
            .with_user(self.expense_user_manager) \
            .with_context(allowed_company_ids=other_company.ids) \
            ._do_refuse('failed')

        # An expense manager having accounting access rights is not able to post the journal entry without access
        # to company_2.
        with self.assertRaises(UserError):
            self.post_expenses(expense_approve.with_user(self.env.user).with_context(allowed_company_ids=main_company.ids))

        # An expense manager having accounting access rights is able to post the journal entry with access to
        # company_2.
        self.post_expenses(expense_approve.with_user(self.env.user).with_context(allowed_company_ids=other_company.ids))

    def test_tax_is_used_when_in_transactions(self):
        """ Ensures that a tax is set to used when it is part of some transactions """
        # Account.move is one type of transaction
        tax_expense = self.env['account.tax'].create({
            'name': 'test_is_used_expenses',
            'amount': '100',
            'include_base_amount': True,
        })

        self.create_expenses({'tax_ids': [Command.set(tax_expense.ids)]})
        self.assertTrue(tax_expense.is_used)

    def test_expense_by_company_with_caba_tax(self):
        """ When using cash basis tax in an expense paid by the company, the transition account should not be used. """

        caba_tag = self.env['account.account.tag'].create({
            'name': 'Cash Basis Tag Final Account',
            'applicability': 'taxes',
        })
        caba_transition_account = self.env['account.account'].create({
            'name': 'Cash Basis Tax Transition Account',
            'account_type': 'asset_current',
            'code': '131001',
        })
        caba_tax = self.env['account.tax'].create({
            'name': 'Cash Basis Tax',
            'tax_exigibility': 'on_payment',
            'amount': 15,
            'cash_basis_transition_account_id': caba_transition_account.id,
            'invoice_repartition_line_ids': [
                Command.create({
                    'factor_percent': 100,
                    'repartition_type': 'base',
                }),
                Command.create({
                    'factor_percent': 100,
                    'repartition_type': 'tax',
                    'tag_ids': caba_tag.ids,
                }),
            ]
        })

        expense = self.create_expenses({
            'payment_mode': 'company_account',
            'tax_ids': [Command.set(caba_tax.ids)],
        })
        expense.action_submit()
        expense.action_approve()
        moves = expense.account_move_id
        tax_lines = moves.line_ids.filtered(lambda line: line.tax_line_id == caba_tax)
        self.assertNotEqual(tax_lines.account_id, caba_transition_account, "The tax should not be on the transition account")
        self.assertEqual(tax_lines.tax_tag_ids, caba_tag, "The tax should still retrieve its tags")

    def test_expense_mandatory_analytic_plan_product_category(self):
        """
        Check that when an analytic plan has a mandatory applicability matching
        product category this is correctly triggered
        """
        self.env['account.analytic.applicability'].create({
            'business_domain': 'expense',
            'analytic_plan_id': self.analytic_plan.id,
            'applicability': 'mandatory',
            'product_categ_id': self.product_a.categ_id.id,
        })

        expense = self.create_expenses({
            'product_id': self.product_a.id,
            'quantity': 350.00,
            'payment_mode': 'company_account',
        })

        expense.action_submit()
        with self.assertRaises(ValidationError, msg="One or more lines require a 100% analytic distribution."):
            expense.action_approve()
        expense.analytic_distribution = {self.analytic_account_1.id: 100.00}
        expense.action_approve()

    def test_expense_no_stealing_from_employees(self):
        """
        Test to check that the company doesn't steal their employee when the commercial_partner_id of the employee partner
        is the company
        """
        self.expense_employee.user_partner_id.parent_id = self.env.company.partner_id
        self.assertEqual(self.env.company.partner_id, self.expense_employee.user_partner_id.commercial_partner_id)

        expense = self.create_expenses({'employee_id': self.expense_employee.id})
        expense.action_submit()
        expense.action_approve()
        move = expense.account_move_id

        self.assertNotEqual(move.commercial_partner_id, self.env.company.partner_id)
        self.assertEqual(move.partner_id, self.expense_employee.user_partner_id)
        self.assertEqual(move.commercial_partner_id, self.expense_employee.user_partner_id)

    def test_expense_set_total_amount_to_0(self):
        """ Checks that amount fields are correctly updating when setting total_amount to 0 """
        expense = self.create_expenses({
            'product_id': self.product_c.id,
            'total_amount_currency': 100.0,
        })
        expense.total_amount_currency = 0.0
        self.assertTrue(expense.currency_id.is_zero(expense.tax_amount))
        self.assertTrue(expense.company_currency_id.is_zero(expense.total_amount))

    def test_expense_set_quantity_to_0(self):
        """ Checks that amount fields except for unit_amount are correctly updating when setting quantity to 0 """
        expense = self.create_expenses({
            'product_id': self.product_b.id,
            'quantity': 10
        })
        expense.quantity = 0
        self.assertTrue(expense.currency_id.is_zero(expense.total_amount_currency))
        self.assertEqual(expense.company_currency_id.compare_amounts(expense.price_unit, self.product_b.standard_price), 0)

    def test_employee_expense_in_foreign_currency(self):
        """ Checks that the currency of the posted entries is always the company currency """
        expense = self.create_expenses({
            'payment_mode': 'own_account',
            'currency_id': self.other_currency.id,
        })
        expense.action_submit()
        expense.action_approve()
        self.assertRecordValues(
            expense.account_move_id,
            [{'amount_total': 500.0, 'currency_id': expense.account_move_id.company_currency_id.id}],
        )

    def test_company_expense_sepa_ct_trust_bypass(self):
        """
        Ensure company-paid expenses using SEPA CT post without requiring a trusted recipient bank account.
        This validates the bypass in account.payment.action_post for expense-originated payments.
        """
        self.env.ref('base.EUR').active = True
        bank_journal = self.company_data['default_journal_bank']
        bank_journal.write({
            'bank_name': 'BNP Paribas',
            'bank_bic': 'GEBABEBB',
            'bank_account_number': 'BE48363523682327',
            'currency_id': self.env.ref('base.EUR').id,
        })

        sepa_ct_line = bank_journal.outbound_payment_method_line_ids.filtered(lambda l: l.code == 'sepa_ct')
        if not sepa_ct_line:
            self.skipTest("SEPA Credit Transfer payment method not available (account_sepa module not installed)")

        expense = self.create_expenses({
            'name': 'Hotel',
            'payment_mode': 'company_account',
            'payment_method_line_id': sepa_ct_line.id,
            'total_amount_currency': 100.00,
            'currency_id': self.env.ref('base.EUR').id,
            'vendor_id': self.partner_a.id,
        })

        expense.action_submit()
        # Should not raise trust validation error despite missing recipient partner bank
        expense.action_approve()

    def test_expense_analytic_vendor_bill_count(self):
        """
        Verify that purchase receipts appear when opening a vendor bill via the smart button,
        and that the vendor bill count matches the records shown.
        """
        expense = self.create_expenses([
            {
                'name': 'Employee PA 2*800 + 15%',
                'analytic_distribution': {self.analytic_account_1.id: 100},
            }])
        expense.action_submit()
        expense.action_approve()

        self.assertEqual('in_receipt', expense.account_move_id.move_type)

        vendor_bill_view = self.analytic_account_1.action_view_vendor_bill()
        self.assertTrue(expense.account_move_id.id in vendor_bill_view['domain'][0][2])

    def test_expense_paid_company_no_autobalancing_line(self):
        """
        Test that when creating the move associated with an expense paid by company, no autobalancing line
        appears when an analytic is added to a move line.
        """
        expense = self.create_expenses({
            'name': 'Expense for John Smith',
            'employee_id': self.expense_employee.id,
            'total_amount_currency': 100.0,
            'product_id': self.product_c.id,
            'payment_mode': 'company_account',
            'company_id': self.company_data['company'].id,
            'tax_ids': [self.tax_sale_a.id],
            })

        expense.action_submit()
        expense.analytic_distribution = {self.analytic_account_1.id: 100.00}
        expense.action_approve()

        # Check that there is no fourth autobalancing line on the account move
        self.assertEqual(expense.account_move_id.line_ids.mapped('balance'), [86.96, 13.04, -100.0])

    def test_remove_company_id_from_hr_expense(self):
        expense = self.create_expenses({
                'name': 'Company PC 1000 + 15%',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'date': '2021-10-12',
                'payment_mode': 'company_account',
                'company_id': self.company_data['company'].id,
                'tax_ids': [Command.set(self.tax_purchase_a.ids)],
            })
        form = Form(expense)
        form.company_id = self.env['res.company']
        self.assertEqual(form.is_editable, False)
        form.company_id = self.env.company
        self.assertEqual(form.is_editable, True)

    def test_expense_branch_company(self):
        """
        Test that when an expense is created in a branch company, the associated move is also in the branch company.
        """
        branch_company = self.setup_other_company(name='Branch', parent_id=self.company_data['company'].id)['company']
        employee = self.env['hr.employee'].sudo().create({
            'name': 'Employee XYZ',
            'company_id': branch_company.id,
        })
        allowed_companies = branch_company + self.company_data['company']
        # Create an expense paid by company
        expense_paid_by_company = self.env['hr.expense'].with_context(allowed_company_ids=allowed_companies.ids).create({
            'employee_id': employee.id,
            'name': 'Company expense',
            'date': self.frozen_today,
            'payment_mode': 'company_account',
            'account_id': self.company_data['default_account_expense'].id,
            'product_id': self.product_c.id,
            'total_amount_currency': 1000.00,
            'currency_id': self.company_data['currency'].id,
            'company_id': branch_company.id,
        })
        expense_paid_by_company.action_submit()
        expense_paid_by_company.action_approve()

        payment_move_company = expense_paid_by_company.account_move_id
        self.assertEqual(payment_move_company.company_id, branch_company)
        self.assertEqual(payment_move_company.origin_payment_id.company_id, branch_company)
        # Create an expense paid by employee
        expense_paid_by_employee = self.env['hr.expense'].with_context(allowed_company_ids=allowed_companies.ids).create({
            'employee_id': employee.id,
            'name': 'Employee expense',
            'date': self.frozen_today,
            'payment_mode': 'own_account',
            'account_id': self.company_data['default_account_expense'].id,
            'product_id': self.product_c.id,
            'total_amount_currency': 2000.00,
            'currency_id': self.company_data['currency'].id,
            'company_id': branch_company.id,
        })
        expense_paid_by_employee.action_submit()
        expense_paid_by_employee.action_approve()
        self.assertEqual(expense_paid_by_employee.account_move_id.company_id, branch_company)

    def test_attachments_on_multiple_posting_from_own_expense(self):
        """ Checks that attachments are not leaked between moves when posting expenses from different employees. """
        employee_2 = self.env['hr.employee'].sudo().create({
            'name': 'expense_employee_2',
            'user_id': self.expense_user_manager_2.id,
            'expense_manager_id': self.expense_user_manager.id,
            'work_contact_id': self.expense_user_manager_2.partner_id.id,
        })
        expenses = expense_1, expense_2 = self.create_expenses([
            {'name': 'Employee 1 expense'},
            {'name': 'Employee 2 expense', 'employee_id': employee_2.id},
        ])
        self.env['ir.attachment'].create([{
            'raw': b"R0lGODdhAQABAIAAAP///////ywAAAAAAQABAAACAkQBADs=",
            'name': f'file_{index}.png',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        } for index, expense in enumerate([expense_1] * 2 + [expense_2] * 3)])

        expenses.action_submit()
        expenses.action_approve()

        self.assertRecordValues(
            expense_1.account_move_id.attachment_ids.sorted('name'),
            [
                {'name': 'file_0.png', 'res_model': 'account.move', 'res_id': expense_1.account_move_id.id},
                {'name': 'file_1.png', 'res_model': 'account.move', 'res_id': expense_1.account_move_id.id},
            ]
        )
        self.assertRecordValues(
            expense_2.account_move_id.attachment_ids.sorted('name'),
            [
                {'name': 'file_2.png', 'res_model': 'account.move', 'res_id': expense_2.account_move_id.id},
                {'name': 'file_3.png', 'res_model': 'account.move', 'res_id': expense_2.account_move_id.id},
                {'name': 'file_4.png', 'res_model': 'account.move', 'res_id': expense_2.account_move_id.id},
            ]
        )

    def test_expense_paid_by_company_with_bill_sent_separately(self):
        """ Test that an expense whose bill is sent separately uses the vendor payable account, so it can be matched with the bill later """
        other_payable_account = self.company_data['default_account_payable'].copy()
        partner = self.env['res.partner'].create({
            'name': 'test partner',
            'property_account_payable_id': other_payable_account.id,
        })

        # 1. Create an expense whose bill is sent separately, the vendor isn't known yet
        expense = self.create_expenses({
            'name': 'Expense with a bill sent separately',
            'payment_mode': 'company_account',
            'total_amount_currency': 100.0,
            'has_existing_bill': True,
        })
        self.assertEqual(expense.account_id, expense.company_id.payable_account_id, "Without vendor, the expense account should be the default payable account")
        expense.action_submit()

        # 2. Set the vendor, the expense can then be approved without waiting for the bill
        expense.vendor_id = partner
        self.assertEqual(expense.account_id, other_payable_account, "The expense account should be the vendor payable account")
        expense.action_approve()
        self.assertEqual(expense.state, 'paid')

        payment_entry = expense.account_move_id
        outstanding_payment_account = self.env['account.account'].with_company(self.env.company).search([('name', '=', 'Outstanding Payments')], limit=1)
        self.assertEqual(
            set(payment_entry.line_ids.account_id.ids),
            {other_payable_account.id, outstanding_payment_account.id},
            "The accounts on the payment entry should be the vendor payable account and the outstanding payment account"
        )
        self.assertRecordValues(payment_entry, [{'partner_id': partner.id}])
        self.assertRecordValues(payment_entry.line_ids, [{'partner_id': partner.id}] * 2)
        payment_entry.action_post()

        # 3. The bill received afterwards is matched with the payment from its outstanding debits
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': partner.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [
                Command.create({
                    'name': 'test bill line',
                    'price_unit': 100.0,
                    'tax_ids': [],
                })
            ]
        })
        bill.action_post()
        payable_move_line = payment_entry.line_ids.filtered(lambda l: l.account_id == other_payable_account)
        bill.js_assign_outstanding_line(payable_move_line.id)
        self.assertTrue(bill.payment_state in ('in_payment', 'paid'), "The bill should be marked as paid/in_payment")
        self.assertTrue(payable_move_line.reconciled, "The payment entry should be reconciled with the bill")

    def test_expense_paid_by_company_with_bill_sent_separately_without_vendor(self):
        """ Test that an expense whose bill is sent separately can be approved without a vendor, its entry then uses
        the default payable account and has to be matched manually with the bill, which can't suggest it
        """
        # 1. Create and approve an expense whose bill is sent separately, without ever knowing the vendor
        expense = self.create_expenses({
            'name': 'Expense with a bill sent separately',
            'payment_mode': 'company_account',
            'total_amount_currency': 100.0,
            'has_existing_bill': True,
        })
        default_payable_account = expense.company_id.payable_account_id
        self.assertEqual(expense.account_id, default_payable_account, "Without vendor, the expense account should be the default payable account")
        expense.action_submit()
        expense.action_approve()
        self.assertEqual(expense.state, 'paid')

        payment_entry = expense.account_move_id
        outstanding_payment_account = self.env['account.account'].with_company(self.env.company).search([('name', '=', 'Outstanding Payments')], limit=1)
        self.assertEqual(
            set(payment_entry.line_ids.account_id.ids),
            {default_payable_account.id, outstanding_payment_account.id},
            "The accounts on the payment entry should be the default payable account and the outstanding payment account"
        )
        self.assertRecordValues(payment_entry, [{'partner_id': False}])
        self.assertRecordValues(payment_entry.line_ids, [{'partner_id': False}] * 2)
        payment_entry.action_post()

        # 2. The bill received afterward can't suggest the payment as it has no partner, so they are matched manually
        partner = self.env['res.partner'].create({'name': 'test partner'})
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': partner.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [
                Command.create({
                    'name': 'test bill line',
                    'price_unit': 100.0,
                    'tax_ids': [],
                })
            ]
        })
        bill.action_post()
        self.assertFalse(bill.invoice_has_outstanding)

        payable_move_line = payment_entry.line_ids.filtered(lambda l: l.account_id == default_payable_account)
        bill_payable_line = bill.line_ids.filtered(lambda l: l.account_id == default_payable_account)
        (payable_move_line + bill_payable_line).reconcile()
        self.assertTrue(bill.payment_state in ('in_payment', 'paid'), "The bill should be marked as paid/in_payment")
        self.assertTrue(payable_move_line.reconciled, "The payment entry should be reconciled with the bill")

    def test_delete_expense_with_attachment(self):
        """ Deleting an expense should also delete its attachments """
        expense = self.create_expenses()
        attachment = self.env['ir.attachment'].create({
            'raw': b"R0lGODdhAQABAIAAAP///////ywAAAAAAQABAAACAkQBADs=",
            'name': 'file.png',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        })

        expense.unlink()
        self.assertFalse(expense.exists())
        self.assertFalse(attachment.exists())

    def test_expense_paid_by_employee_with_linked_bill_other_company(self):
        """ The payment entry of an expense paid by the employee whose bill is sent separately must use a bank journal
        of the expense company, not of the current company
        """
        other_company = self.company_data_2['company']
        other_company_employee = self.env['hr.employee'].sudo().create({
            'name': 'other_company_employee',
            'user_id': self.expense_user_employee.id,
            'company_id': other_company.id,
        })
        vendor = self.env['res.partner'].create({'name': 'test partner'})
        expense = self.create_expenses({
            'name': 'Expense matched to bill',
            'employee_id': other_company_employee.id,
            'company_id': other_company.id,
            'payment_mode': 'own_account',
            'total_amount_currency': 100.0,
            'has_existing_bill': True,
            'vendor_id': vendor.id,
        })

        # The current company is the main one, the expense is approved at submission as the employee has no approver
        expense.with_context(allowed_company_ids=(self.company_data['company'] + other_company).ids).action_submit()
        self.assertEqual(expense.state, 'approved')
        self.assertRecordValues(expense.account_move_id, [{
            'company_id': other_company.id,
            'journal_id': self.company_data_2['default_journal_bank'].id,
        }])

    def test_expense_paid_by_employee_with_linked_bill(self):
        """
        Test the flow of an expense paid by the employee with a bill sent separately

        bill sent separately (BILL):
        account | debit | credit | partner
        ----------------------------------
        product | 75    | 0      |
        tax     | 25    | 0      |
        payable | 0     | 100    | vendor <- RECONCILED (02)

        debt transfer entry (MISC):
        account | debit | credit | partner
        ----------------------------------
        payable | 0     | 100    | employee <- RECONCILED (01)
        payable | 100   | 0      | vendor <- RECONCILED (02)

        payment move (PNBK):
        account     | debit | credit | partner
        --------------------------------------
        payable     | 100   | 0      | employee <- RECONCILED (01)
        outstanding | 0     | 100    | employee <- RECONCILED (03)

        Finally, when the user will confirm the payment, create the bank statement line and reconcile it:
        Bank statement line (BNK):
        account     | debit | credit | partner
        --------------------------------------
        outstanding | 100   | 0      | employee <- RECONCILED (03)
        bank        | 0     | 100    |

        RECONCILED (02):
        Done by the user once the bill is received, between the bill and the debt transfer entry.
        Mark the bill as paid and transfer the debt from the vendor to the employee

        RECONCILED (01):
        Reconciliation between the payment move and the debt transfer entry. Transfer the debt to the employee

        RECONCILED (03):
        Done afterward by the user, mark the expense as paid
        """
        # Create data
        other_payable_account = self.company_data['default_account_payable'].copy()
        partner = self.env['res.partner'].create({
            'name': 'test partner',
            'property_account_payable_id': other_payable_account.id,
        })
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': partner.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [
                Command.create({
                    'name': 'test bill line',
                    'price_unit': 100.0,
                })
            ]
        })
        bill.action_post()

        expense = self.create_expenses({
            'name': 'Expense matched to bill',
            'payment_mode': 'own_account',
            'total_amount_currency': 100.0,
            'has_existing_bill': True,
            'vendor_id': partner.id,
        })

        # post expense
        expense.action_submit()
        expense.action_approve()
        self.post_expenses(expense)

        # check accounts on payment entry
        payment_entry = expense.account_move_id
        outstanding_payment_account = self.env['account.account'].with_company(self.env.company).search([('name', '=', 'Outstanding Payments')], limit=1)
        self.assertSetEqual(
            set(payment_entry.line_ids.account_id.ids),
            {other_payable_account.id, outstanding_payment_account.id},
        )
        self.assertEqual(expense.state, self.env['account.move']._get_invoice_in_payment_state())

        # check the payment entry is reconciled with the debt transfer entry
        payable_move_line = payment_entry.line_ids.filtered(lambda l: l.account_id == other_payable_account)
        self.assertTrue(payable_move_line.reconciled, "The payment entry should be reconciled with the debt transfer entry")

        # check amounts and partners on debt transfer move
        debt_transfer_move = payable_move_line.reconciled_lines_excluding_exchange_diff_ids.move_id
        employee_partner = self.expense_employee.user_id.partner_id
        self.assertRecordValues(debt_transfer_move.line_ids, [
            {'debit': 100.0, 'credit': 0.0, 'partner_id': partner.id, 'account_id': other_payable_account.id},
            {'debit': 0.0, 'credit': 100.0, 'partner_id': employee_partner.id, 'account_id': other_payable_account.id},
        ])

        # the bill is matched with the vendor side of the debt transfer entry
        self.assertEqual(bill.payment_state, 'not_paid')
        vendor_line = debt_transfer_move.line_ids.filtered(lambda l: l.partner_id == partner)
        bill.js_assign_outstanding_line(vendor_line.id)
        self.assertEqual(bill.payment_state, 'paid', "The bill should be marked as paid")

        # create a bank statement line and reconcile it with the payment move -> expense should be marked as paid
        payment_entry.origin_payment_id.action_post()
        bank_line = self.env['account.bank.statement.line'].create({
            'date': fields.Date.today(),
            'journal_id': self.company_data['default_journal_bank'].id,
            'payment_ref': 'test bank line',
            'partner_id': employee_partner.id,
            'amount': -100.0,
        })

        # Reconcile lines to check expense is marked as 'paid'
        bank_line_to_reconcile = bank_line.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_current')
        payment_line_to_reconcile = payment_entry.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_current')
        bank_line_to_reconcile.account_id = payment_line_to_reconcile.account_id
        (bank_line_to_reconcile + payment_line_to_reconcile).reconcile()
        self.assertEqual(expense.state, 'paid')

    def test_expense_paid_by_employee_with_linked_bill_reset_and_refuse(self):
        """ Resetting or refusing an approved expense paid by the employee whose bill is sent separately must reverse its
        debt transfer entry, else the vendor and the employee keep an open balance and approving it again doubles it
        """
        vendor = self.env['res.partner'].create({'name': 'test partner'})
        employee_partner = self.expense_employee.user_id.partner_id
        expense_to_reset, expense_to_refuse = [self.create_expenses({
            'name': name,
            'payment_mode': 'own_account',
            'total_amount_currency': amount,
            'has_existing_bill': True,
            'vendor_id': vendor.id,
        }) for name, amount in (('Expense to reset', 100.0), ('Expense to refuse', 200.0))]
        expenses = expense_to_reset + expense_to_refuse
        expenses.action_submit()
        # The approver is not an accountant
        expenses.with_user(self.expense_user_manager).action_approve()
        self.assertRecordValues(expenses, [{'state': 'approved'}] * 2)
        payment_moves = expenses.account_move_id
        debt_transfer_moves = payment_moves.line_ids.reconciled_lines_excluding_exchange_diff_ids.move_id - payment_moves
        self.assertEqual(len(debt_transfer_moves), 2)

        expense_to_reset.with_user(self.expense_user_manager).action_reset()
        expense_to_refuse.with_user(self.expense_user_manager)._do_refuse('Wrong expense')
        self.assertRecordValues(expenses, [{'state': 'draft'}, {'state': 'refused'}])
        self.assertFalse(payment_moves.exists(), "The draft payment entries should be deleted")
        self.assertEqual(
            debt_transfer_moves.reversal_move_ids.reversed_entry_id, debt_transfer_moves,
            "The posted debt transfer entries should be reversed",
        )

        def get_payable_balance_and_residual(partner):
            lines = self.env['account.move.line'].search([
                ('partner_id', '=', partner.id),
                ('account_id.account_type', '=', 'liability_payable'),
                ('parent_state', '=', 'posted'),
            ])
            return sum(lines.mapped('balance')), sum(lines.mapped('amount_residual'))

        self.assertEqual(get_payable_balance_and_residual(vendor), (0.0, 0.0), "The vendor should have no outstanding debit left")
        self.assertEqual(get_payable_balance_and_residual(employee_partner), (0.0, 0.0), "Nothing should be owed to the employee anymore")

        # Approving the expense again only transfers its debt once
        expense_to_reset.action_submit()
        expense_to_reset.with_user(self.expense_user_manager).action_approve()
        self.assertEqual(get_payable_balance_and_residual(vendor), (100.0, 100.0), "The vendor debit waits for the bill")
        self.assertEqual(
            get_payable_balance_and_residual(employee_partner), (-100.0, 0.0),
            "The debt towards the employee is already matched with the draft payment entry",
        )

        self.post_expenses(expense_to_reset)
        self.assertEqual(get_payable_balance_and_residual(employee_partner), (0.0, 0.0), "The payment settles the debt towards the employee")

    def test_expense_paid_by_employee_with_linked_bill_reimbursement_partner(self):
        """
        The reimbursement of an expense paid by the employee with a bill sent separately
        must go to the employee's work contact and bank account, as for any other expense
        paid by the employee, even when the employee has no user.
        """
        vendor = self.env['res.partner'].create({'name': 'test vendor'})
        employee = self.env['hr.employee'].sudo().create({
            'name': 'Employee without user',
            'expense_manager_id': self.expense_user_manager.id,
        })
        bank_account = self.env['res.partner.bank'].sudo().create({
            'account_number': 'BE15001559627230',
            'partner_id': employee.work_contact_id.id,
            'allow_out_payment': True,
        })
        employee.bank_account_ids = [Command.link(bank_account.id)]
        self.assertFalse(employee.user_id)

        expense = self.create_expenses({
            'name': 'Expense with a bill sent separately',
            'employee_id': employee.id,
            'payment_mode': 'own_account',
            'total_amount_currency': 100.0,
            'has_existing_bill': True,
            'vendor_id': vendor.id,
        })
        expense.action_submit()
        expense.action_approve()
        self.post_expenses(expense)

        payment_entry = expense.account_move_id
        payment = payment_entry.origin_payment_id
        self.assertRecordValues(payment, [{
            'partner_id': employee.work_contact_id.id,
            'partner_bank_id': bank_account.id,
        }])
        payable_line = payment_entry.line_ids.filtered(lambda l: l.account_type == 'liability_payable')
        self.assertTrue(payable_line.reconciled, "The payment entry should be reconciled with the debt transfer entry")
        debt_transfer_move = payable_line.reconciled_lines_excluding_exchange_diff_ids.move_id
        self.assertRecordValues(debt_transfer_move.line_ids.sorted('balance'), [
            {'partner_id': employee.work_contact_id.id, 'balance': -100.0},
            {'partner_id': vendor.id, 'balance': 100.0},
        ])

    def test_expense_team_approver_refuse_mixed_selection(self):
        """
        - Set up a team approver and a subordinate, creating one submitted expense for each.
        - Verify the approver cannot approve their own expense, but can approve the subordinate's.
        - Refuse both expenses together to ensure a `UserError` is raised with a reason only for the invalid expense
        (own expense), then verify the subordinate's expense opens the refusal wizard successfully.
        """
        team_approver = mail_new_test_user(
            self.env,
            login='expense_team_approver',
            groups='base.group_user,hr_expense.group_hr_expense_team_approver',
        )
        approver_employee = self.env['hr.employee'].sudo().create({
            'name': 'approver_employee',
            'user_id': team_approver.id,
            'expense_manager_id': self.expense_user_manager.id,
        })
        subordinate_employee = self.env['hr.employee'].sudo().create({
            'name': 'subordinate_employee',
            'parent_id': approver_employee.id,
        })
        own_expense = self.create_expenses({'name': 'Own expense', 'employee_id': approver_employee.id})
        subordinate_expense = self.create_expenses({'name': 'Subordinate expense', 'employee_id': subordinate_employee.id})
        expenses = own_expense + subordinate_expense
        expenses.action_submit()
        self.assertRecordValues(expenses, [{'state': 'submitted'}, {'state': 'submitted'}])

        own_expense_as_approver = own_expense.with_user(team_approver)
        subordinate_expense_as_approver = subordinate_expense.with_user(team_approver)
        self.assertFalse(own_expense_as_approver.can_approve)
        self.assertTrue(subordinate_expense_as_approver.can_approve)

        with self.assertRaises(UserError) as error:
            (own_expense_as_approver + subordinate_expense_as_approver).action_refuse()
        self.assertIn("Own expense: It is your own expense", error.exception.args[0])
        self.assertNotIn("Subordinate expense", error.exception.args[0])

        action = subordinate_expense_as_approver.action_refuse()
        self.assertEqual(action['res_model'], 'hr.expense.refuse.wizard')

    def test_expense_split_preserves_manager_and_department(self):
        """ Test that when an expense is split, the resulting expenses inherit the manager and department of the original expense."""

        department = self.env['hr.department'].sudo().create({'name': 'R&D Department'})
        custom_manager = self.expense_user_manager_2

        expense = self.create_expenses({'total_amount_currency': 100.0})
        expense.write({
            'department_id': department.id,
            'manager_id': custom_manager.id,
            'state': 'approved',
        })

        if 'approval_state' in expense:
            expense.write({'approval_state': 'approved'})

        self.assertNotEqual(expense.state, 'draft', "La dépense ne doit plus être en draft.")

        line_vals = {
            'expense_id': expense.id,
            'product_id': self.product_c.id,
            'employee_id': self.expense_employee.id,
        }
        if 'approval_state' in self.env['hr.expense.split']._fields:
            line_vals['approval_state'] = 'approved'

        wizard = self.env['hr.expense.split.wizard'].with_context(active_ids=expense.ids, active_model='hr.expense').create({
            'expense_id': expense.id,
            'expense_split_line_ids': [
                Command.create(dict(line_vals, name='Split 1', total_amount_currency=40.0)),
                Command.create(dict(line_vals, name='Split 2', total_amount_currency=60.0)),
            ]
        })

        wizard.action_split_expense()
        split_expenses = self.env['hr.expense'].search([('employee_id', '=', self.expense_employee.id)])

        self.assertTrue(len(split_expenses) >= 2)
        for split_expense in split_expenses:
            self.assertEqual(split_expense.department_id, department)
            self.assertEqual(split_expense.manager_id, custom_manager)
