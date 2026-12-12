# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo import Command, fields
from odoo.exceptions import AccessError, RedirectWarning, UserError, ValidationError
from odoo.tests import Form, HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr.tests.test_utils import get_admin_employee
from odoo.addons.hr_expense.tests.common import TestExpenseCommon, account_less_only
from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('-at_install', 'post_install')
class TestExpenses(TestExpenseCommon, HttpCase):
    #############################################
    #  Test Expense flows
    #############################################
    _test_user_groups = None  # FIXME list needed groups

    _test_independent_company_xmlid = 'base.test_company_with_branch'


    #############################################
    #  Test Multi-currency
    #############################################


    #############################################
    #  Test Corner Cases
    #############################################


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

    def test_dashboard_cards_are_search_filters(self):
        """ Clicking on a card of the dashboard toggles the search filter named after the key of the card """
        search_view = self.env.ref('hr_expense.hr_expense_view_search')
        search_arch = etree.fromstring(self.env['hr.expense'].get_view(search_view.id, 'search')['arch'])
        self.assertLessEqual(set(self.env['hr.expense'].get_expense_dashboard()), set(search_arch.xpath('//filter/@name')))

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

        expenses.action_submit()  # This expense should not be updated any more
        product.standard_price = 300.0
        self.assertRecordValues(expenses.sorted('name'), [
            {'name': 'test no update', 'price_unit':  100.0, 'quantity': 1, 'total_amount':  100.0},
            {'name':    'test update', 'price_unit': 1000.0, 'quantity': 1, 'total_amount': 1000.0},  # no update
        ])

    def test_expense_multi_company(self):
        main_company = self.company
        other_company = self.company_2
        self.expense_employee.sudo().company_id = other_company

        # The expense employee is able to create an expense for company_2.
        # product_a needs a standard_price in company_2
        self.product_a.with_context(allowed_company_ids=self.company_2.ids).standard_price = 100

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
            {'company_id': self.company_2.id},
            {'company_id': self.company_2.id},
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


    def test_remove_company_id_from_hr_expense(self):
        expense = self.create_expenses({
                'name': 'Company PC 1000',
                'employee_id': self.expense_employee.id,
                'product_id': self.product_c.id,
                'total_amount_currency': 1000.00,
                'date': '2021-10-12',
                'payment_mode': 'company_account',
                'company_id': self.company.id,
            })
        form = Form(expense)
        form.company_id = self.env['res.company']
        self.assertEqual(form.is_editable, False)
        form.company_id = self.env.company
        self.assertEqual(form.is_editable, True)

    def test_expense_team_approver_refuse_mixed_selection(self):
        """
        - Set up a team approver and a subordinate, creating one submitted expense for each.
        - Verify the approver cannot approve their own expense, but can approve the subordinate's.
        - Refuse both expenses together: an approver may refuse their own expense, the refusal wizard opens for both.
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

        action = (own_expense_as_approver + subordinate_expense_as_approver).action_refuse()
        self.assertEqual(action['res_model'], 'hr.expense.refuse.wizard')

    def test_expense_report_unreadable_receipt(self):
        """ A receipt that cannot be read stops the report with a warning leading to its expense """
        expense = self.create_expenses({'name': "Damaged receipt"})
        self.env['ir.attachment'].create({
            'name': 'damaged.pdf',
            'raw': b'%PDF-1.4\n%%EOF\n',
            'mimetype': 'application/pdf',
            'res_model': 'hr.expense',
            'res_id': expense.id,
        })
        report = self.env['ir.actions.report'].with_context(force_report_rendering=True)
        with self.allow_pdf_render(), self.assertRaises(RedirectWarning) as error:
            report._render_qweb_pdf('hr_expense.action_report_hr_expense', expense.ids)
        self.assertIn("Damaged receipt: damaged.pdf", error.exception.args[0])
        self.assertEqual(error.exception.args[1]['res_id'], expense.id)

    def test_expense_approve_duplicate_wizard_acts_on_approved_expense_only(self):
        """ The duplicate wizard lists every duplicate, but only approves or refuses the expense being approved """
        expense_a, expense_b, expense_c = expenses = self.create_expenses([{'name': name} for name in ("A", "B", "C")])
        expenses.action_submit()

        action = expense_a.action_approve()
        wizard = self.env[action['res_model']].with_context(action['context']).create({})
        self.assertEqual(wizard.expense_ids, expenses)
        wizard.action_approve()
        self.assertRecordValues(expenses, [{'state': 'approved'}, {'state': 'submitted'}, {'state': 'submitted'}])

        action = expense_c.action_approve()
        wizard = self.env[action['res_model']].with_context(action['context']).create({})
        wizard.action_refuse()
        self.assertRecordValues(expenses, [{'state': 'approved'}, {'state': 'submitted'}, {'state': 'refused'}])
        self.assertEqual(expense_b.state, 'submitted')

    def test_expense_approve_duplicate_wizard_checks_approval_rights(self):
        """ The duplicate wizard does not approve what its user could not approve directly """
        team_approver = mail_new_test_user(
            self.env,
            login='expense_team_approver_duplicate',
            groups='base.group_user,hr_expense.group_hr_expense_team_approver',
        )
        team_leader = self.env['hr.employee'].sudo().create({'name': 'team_leader', 'user_id': self.expense_user_manager_2.id})
        approver_employee = self.env['hr.employee'].sudo().create({
            'name': 'approver_employee',
            'user_id': team_approver.id,
            'parent_id': team_leader.id,
        })
        own_expense = self.create_expenses({'name': "Own expense", 'employee_id': approver_employee.id})
        own_expense.action_submit()

        wizard = self.env['hr.expense.approve.duplicate'].with_user(team_approver).with_context(
            active_model='hr.expense',
            active_ids=own_expense.ids,
        ).create({'expense_ids': [Command.set(own_expense.ids)]})
        with self.assertRaisesRegex(UserError, "It is your own expense"):
            wizard.action_approve()
        self.assertEqual(own_expense.state, 'submitted')

    def test_expense_manager_can_always_set_employee(self):
        """Test that users with access rights to `hr.expense` can set the employee on them
        by using the usual form view, even if they do not have access rights to `hr.employee`
        """
        employee_1 = self.expense_employee
        employee_2 = self.env['hr.employee'].sudo().create({'name': 'employee2'})
        expense = self.env['hr.expense'].create({
            'name': 'expense_for_tour_0',
            'employee_id': employee_2.id,
            'product_id': self.product_c.id,
            'total_amount': 1,
        })
        manager = self.expense_user_manager
        found_employees = self.env['hr.employee'].with_user(manager).name_search('expense_employee')
        self.assertIn(employee_1.id, [emp_id for emp_id, _ in found_employees])

        with Form(expense.with_user(manager)) as exp_form:
            exp_form.employee_id = employee_1
        self.assertEqual(expense.employee_id.id, employee_1.id, "Employee should have been changed by tour")

    def test_no_zero_amount_expense_in_expense(self):
        """
            The test ensures that attempting to submit an expense with a zero amount fails as expected
            and that a valid amount can be set subsequently.
        """
        expense = self.create_expenses({'name': 'expense_for_tour'})
        manager = self.expense_user_manager
        exp_gen = self.env.ref('hr_expense.product_product_no_cost')

        # Draft expense can be saved with 0.0 amount, but submitting it must raise ValidationError
        with Form(expense.with_user(manager)) as exp_form:
            exp_form.product_id = exp_gen
            exp_form.total_amount_currency = 0.0
        with self.assertRaises(ValidationError):
            with self.cr.savepoint():
                expense.with_user(manager).action_submit()
        self.assertEqual(expense.state, 'draft')

        # Setting a valid non-zero amount allows submission
        with Form(expense.with_user(manager)) as exp_form:
            exp_form.total_amount_currency = 10.0
        expense.with_user(manager).action_submit()
        self.assertEqual(expense.state, 'submitted')

        # Setting total amount back to 0.0 on a submitted expense fails validation
        with self.assertRaises(ValidationError):
            with self.cr.savepoint():
                with Form(expense.with_user(manager)) as exp_form:
                    exp_form.total_amount_currency = 0.0

        self.assertEqual(expense.total_amount_currency, 10.0, "Expense amount should have been set by tour")

    def test_tour_expenses(self):
        admin_user = self.env.ref('base.user_admin')
        self.admin_employee = get_admin_employee(self.env(user=admin_user))
        Expense = self.env['hr.expense'].with_user(admin_user)

        # Open My Expenses list/kanban/form views and check dashboard
        views = Expense.get_views([
            (self.env.ref('hr_expense.view_my_expenses_tree').id, 'list'),
            (self.env.ref('hr_expense.hr_expense_kanban_view_header').id, 'kanban'),
            (self.env.ref('hr_expense.hr_expense_view_form').id, 'form'),
        ])
        self.assertIn('list', views['views'])
        self.assertIn('kanban', views['views'])
        self.assertIn('form', views['views'])

        dashboard_before = Expense.get_expense_dashboard([])
        self.assertEqual(
            set(dashboard_before.keys()),
            {'draft', 'submitted', 'to_pay'},
        )
        self.assertEqual(dashboard_before['to_pay']['description'], 'Waiting Reimbursement')

        # Filter by Waiting Reimbursement domain
        to_pay_domain = [('payment_mode', '=', 'own_account'), ('state', '=', 'approved')]
        Expense.web_search_read(to_pay_domain, {'name': {}, 'state': {}, 'total_amount': {}})

        # Create a new expense with [COMM] Communication and total 100
        comm_product = self.env.ref('hr_expense.expense_product_communication')
        with Form(Expense) as exp_form:
            exp_form.product_id = comm_product
            exp_form.total_amount_currency = 100.0
        new_expense = exp_form.save()
        self.assertEqual(new_expense.product_id, comm_product)
        self.assertEqual(new_expense.total_amount_currency, 100.0)

        dashboard_after = Expense.get_expense_dashboard([])
        self.assertAlmostEqual(
            dashboard_after['draft']['amount'] - dashboard_before['draft']['amount'],
            new_expense.total_amount,
        )

        # Expenses Analysis list view also loads cleanly
        analysis_views = Expense.get_views([
            (self.env.ref('hr_expense.hr_expense_view_expenses_analysis_tree').id, 'list'),
        ])
        self.assertIn('list', analysis_views['views'])

    def test_tour_expense_product(self):
        self.expense_user_manager.group_ids |= self.env.ref("product.group_product_manager")

        expense_1, expense_2 = self.create_expenses([
            {
                'name': 'Expense 1',
                'product_id': self.product_a.id,
            },
            {
                'name': 'Expense 2',
                'product_id': self.product_b.id,
            },
        ])

        self.env.flush_all()
        product_form_view = self.env.ref('hr_expense.product_product_expense_form_view')
        manager = self.expense_user_manager

        # Product A & B have linked draft expenses -> warning returned before updating cost
        warning_a = self.product_a.with_user(manager).get_standard_price_update_warning(2.0)
        self.assertTrue(warning_a)
        with Form(self.product_a.with_user(manager), view=product_form_view) as prod_form:
            prod_form.standard_price = 2.0

        warning_b = self.product_b.with_user(manager).get_standard_price_update_warning(6.0)
        self.assertTrue(warning_b)
        with Form(self.product_b.with_user(manager), view=product_form_view) as prod_form:
            prod_form.standard_price = 6.0

        # Product C has no linked draft expense -> no warning
        warning_c = self.product_c.with_user(manager).get_standard_price_update_warning(3.0)
        self.assertFalse(warning_c)
        with Form(self.product_c.with_user(manager), view=product_form_view) as prod_form:
            prod_form.standard_price = 3.0

        self.assertEqual(
            self.product_a.standard_price,
            2.0,
            "The price of Product A should be updated to 2.0",
        )
        self.assertEqual(
            self.product_b.standard_price,
            6.0,
            "The price of Product B should be updated to 6.0",
        )
        self.assertEqual(
            self.product_c.standard_price,
            3.0,
            "The price of Product C should be updated to 3.0",
        )

    @account_less_only
    def test_tour_expense_pay(self):
        """ Without accounting, the Pay button of an approved expense marks it as paid """
        expense = self.create_expenses({'name': 'Expense to pay'})
        expense.action_submit()
        expense.action_approve()
        self.assertEqual(expense.state, 'approved')

        expense_as_manager = expense.with_user(self.expense_user_manager)
        self.assertTrue(expense_as_manager.can_pay)
        self.assertEqual(expense_as_manager.nb_attachment, 0)
        expense_as_manager.action_pay()
        self.assertEqual(expense.state, 'paid')
        self.assertFalse(expense_as_manager.can_pay)

    def _setup_state_expenses(self):
        self.expenses_employee = self.create_expenses({
            'name': 'Expense Employee 1',
        })
        self.expenses_company = self.create_expenses({
            'name': 'Expense Company 1',
            'payment_mode': 'company_account',
            'total_amount_currency': 1000,
            'date': '2017-01-01',
        })
        self.expenses_all = self.expenses_employee + self.expenses_company

    def test_expense_company_paid_is_paid_on_approval(self):
        """ Without accounting, there is nothing left to do for an expense paid by the company once approved """
        self._setup_state_expenses()
        self.expenses_company.action_submit()
        self.assertEqual(self.expenses_company.state, 'submitted')
        self.expenses_company.action_approve()
        self.assertEqual(self.expenses_company.state, 'paid')
        with self.assertRaises(UserError):  # Nothing to reimburse
            self.expenses_company.action_pay()

    def test_expense_payment_mode_chosen_before_submission(self):
        """ The payment mode decides who is paid: it can't change once the expense is submitted """
        self._setup_state_expenses()
        self.expenses_employee.action_submit()
        self.expenses_employee.action_approve()
        with self.assertRaises(UserError):
            self.expenses_employee.with_user(self.expense_user_manager).payment_mode = 'company_account'
        self.assertRecordValues(self.expenses_employee, [{'payment_mode': 'own_account', 'state': 'approved'}])

    def test_expense_mandatory_analytic_plan_on_approval(self):
        """ A mandatory analytic plan of the expenses is checked when approving, as the approve buttons ask for """
        self._setup_state_expenses()
        self.env['account.analytic.applicability'].create({
            'business_domain': 'expense',
            'analytic_plan_id': self.analytic_plan.id,
            'applicability': 'mandatory',
        })
        self.expenses_employee.action_submit()

        with self.assertRaises(ValidationError):
            self.expenses_employee.with_context(validate_analytic=True).action_approve()
        self.assertEqual(self.expenses_employee.state, 'submitted')

        self.expenses_employee.analytic_distribution = {self.analytic_account_1.id: 100}
        self.expenses_employee.with_context(validate_analytic=True).action_approve()
        self.assertEqual(self.expenses_employee.state, 'approved')

    def test_expense_state_autovalidation(self):
        """ Test the auto-validation flow skips 'submitted' state when there is no manager"""
        self._setup_state_expenses()
        self.expense_employee.sudo().expense_manager_id = False
        self.expenses_all.sudo().manager_id = False
        self.expenses_all.action_submit()
        self.assertSequenceEqual(['approved', 'paid'], self.expenses_all.mapped('state'))

    def test_import_expense_from_email_several_employees(self):
        """When a user has several employees' profiles from different companies, the right record should be selected"""
        user = self.expense_user_employee
        company_2 = self.add_company('base.test_company_template')
        user.company_ids += company_2
        user.company_id = company_2.id

        # Create a second employee linked to the user for another company
        company_2_employee = self.env['hr.employee'].sudo().create({
            'name': 'expense_employee_2',
            'company_id': company_2.id,
            'user_id': user.id,
            'work_email': user.email,
        }).sudo(False)

        message_parsed = {
            'message_id': "the-world-is-a-ghetto",
            'subject': 'New expense',
            'email_from': user.email,
            'to': 'catchall@yourcompany.com',
            'body': "Don't you know, that for me, and for you",
            'attachments': [],
        }
        expense = self.env['hr.expense'].message_new(message_parsed)
        self.assertRecordValues(expense, [{
            'employee_id': company_2_employee.id,
        }])

    def test_import_expense_from_email_employee_without_user(self):
        """ When an employee is not linked to a user, he has to be able to create expenses from email """
        employee = self.expense_employee
        employee.sudo().user_id = False

        message_parsed = {
            'message_id': "the-world-is-a-ghetto",
            'subject': 'New expense',
            'email_from': employee.work_email,
            'to': 'catchall@yourcompany.com',
            'body': "Don't you know, that for me, and for you",
            'attachments': [],
        }

        expense = self.env['hr.expense'].message_new(message_parsed)
        self.assertRecordValues(expense, [{
            'employee_id': employee.id,
        }])

    def test_import_expense_from_mail_parsing_subjects(self):
        def assertParsedValues(subject, currencies, exp_description, exp_amount, exp_product, exp_currency):
            product, amount, currency_id, description = self.env['hr.expense'] \
                .with_user(self.expense_user_employee) \
                ._parse_expense_subject(subject, currencies)

            self.assertEqual(product, exp_product)
            self.assertAlmostEqual(amount, exp_amount)
            self.assertEqual(description, exp_description)
            self.assertEqual(currency_id, exp_currency)

        # Without Multi currency access
        assertParsedValues(
            "product_a bar $1205.91 electro wizard",
            self.currency,
            "bar electro wizard",
            1205.91,
            self.product_a,
            self.currency,
        )

        # subject having other currency then company currency, it should ignore other currency then company currency
        assertParsedValues(
            f'foo bar {self.other_currency.symbol}1406.91 royal giant',
            self.currency,
            f'foo bar {self.other_currency.symbol} royal giant',
            1406.91,
            self.env['product.product'],
            self.currency,
        )

        # With Multi currency access
        self.expense_user_employee.group_ids |= self.env.ref('base.group_multi_currency')
        assertParsedValues(
            "product_a foo bar $2205.92 elite barbarians",
            self.currency,
            "foo bar elite barbarians",
            2205.92,
            self.product_a,
            self.currency,
        )
        # subject having other currency then company currency, it should accept other currency because multi currency is activated
        assertParsedValues(
            f'product_a {self.other_currency.symbol}2510.90 chhota bheem',
            self.currency + self.other_currency,
            "chhota bheem",
            2510.90,
            self.product_a,
            self.other_currency,
        )

        # subject without product and currency, should take company currency and default product
        assertParsedValues(
            "foo bar 109.96 spear goblins",
            self.currency + self.other_currency,
            "foo bar spear goblins",
            109.96,
            self.env['product.product'],
            self.currency,
        )

        # subject with currency symbol at end
        assertParsedValues(
            "product_a foo bar 2910.94$ inferno dragon",
            self.currency + self.other_currency,
            "foo bar inferno dragon",
            2910.94,
            self.product_a,
            self.currency,
        )

        # subject with no amount and product
        assertParsedValues(
            "foo bar mega knight",
            self.currency + self.other_currency,
            "foo bar mega knight",
            0.0,
            self.env['product.product'],
            self.currency,
        )

        # price with a comma
        assertParsedValues(
            "foo bar 291,56$ mega knight",
            self.currency + self.other_currency,
            "foo bar mega knight",
            291.56,
            self.env['product.product'],
            self.currency,
        )

        # price different decimals than currency
        assertParsedValues(
            "foo bar 291$ mega knight",
            self.currency + self.other_currency,
            "foo bar mega knight",
            291.0,
            self.env['product.product'],
            self.currency,
        )
        assertParsedValues(
            "product_a foo bar 291.5$ mega knight",
            self.currency + self.other_currency,
            "foo bar mega knight",
            291.5,
            self.product_a,
            self.currency,
        )

    def test_import_expense_from_mail_action_submit_errors(self):
        """ Make sure we get the expected UserError when trying to validate an expense with no product """
        message = {
            'message_id': "the-world-is-a-ghetto",
            'subject': 'no product code 800',
            'email_from': self.expense_user_employee.email,
            'to': 'catchall@yourcompany.com',
            'body': "Don't you know, that for me, and for you",
            'attachments': [],
        }

        expense = self.env['hr.expense'].message_new(message)
        self.assertRaisesRegex(ValidationError, "Select a product to proceed.", expense.action_submit)

    def test_expense_access_rights(self):
        """ The expense employee can't be able to create an expense for someone else. """

        expense_employee_2 = self.env['hr.employee'].sudo().create({
            'name': 'expense_employee_2',
            'user_id': self.env.user.id,
            'work_contact_id': self.env.user.partner_id.id,
        }).sudo(False)

        with self.assertRaises(AccessError):
            self.env['hr.expense'].with_user(self.expense_user_employee).create({
                'name': "Superboy costume washing",
                'employee_id': expense_employee_2.id,
                'product_id': self.product_a.id,
                'quantity': 1,
            })

        expense = self.env['hr.expense'].with_user(self.expense_user_employee).create({
            'name': 'expense_1',
            'date': '2016-01-01',
            'product_id': self.product_a.id,
            'quantity': 10.0,
            'employee_id': self.expense_employee.id,
        })

        # The expense employee shouldn't be able to bypass the submit state.
        with self.assertRaises(UserError):
            expense.with_user(self.expense_user_employee).state = 'approved'
        expense.with_user(self.expense_user_employee).state = 'draft'  # Should not raise

        expense.with_user(self.expense_user_employee).action_submit()
        self.assertEqual(expense.state, 'submitted')

        # Employee can also revert from the submitted state to a draft state
        expense.with_user(self.expense_user_employee).action_reset()
        self.assertEqual(expense.state, 'draft')

    def test_expense_employee_resets_own_refused_expense(self):
        """ An employee resets their own refused expense to fix and resubmit it, not an approved one nor someone else's """
        expense_refused, expense_approved = self.create_expenses([
            {'name': "Refused", 'total_amount_currency': 100.0},
            {'name': "Approved", 'total_amount_currency': 200.0},
        ])
        (expense_refused + expense_approved).action_submit()
        expense_refused._do_refuse("Wrong receipt")
        expense_approved.action_approve()

        expense_refused.with_user(self.expense_user_employee).action_reset()
        self.assertEqual(expense_refused.state, 'draft')
        with self.assertRaises(UserError):
            expense_approved.with_user(self.expense_user_employee).action_reset()

        expense_refused.action_submit()
        expense_refused._do_refuse("Wrong receipt again")
        colleague = new_test_user(self.env, login='expense_colleague_reset', groups='base.group_user')
        self.env.invalidate_all()  # The values cached by the setup would skip the access checks
        # AccessError without Invoicing; with it, reading `account_move_state` (related, superuser) caches the expense,
        # so `can_reset` raises a UserError
        with self.assertRaises((AccessError, UserError)):
            expense_refused.with_user(colleague).action_reset()
        self.assertEqual(expense_refused.state, 'refused')

    def test_expense_access_rights_user(self):
        # The expense base user (without other rights) is able to create and read sheet

        user = new_test_user(self.env, login='test-expense', groups='base.group_user')
        expense_employee = self.env['hr.employee'].sudo().create({
            'name': 'expense_employee_base_user',
            'user_id': user.id,
            'work_contact_id': user.partner_id.id,
            'expense_manager_id': self.expense_user_manager.id,
            'address_id': user.partner_id.id,
        }).sudo(False)

        expense = self.env['hr.expense'].with_user(user).create({
            'name': 'First Expense for employee',
            'employee_id': expense_employee.id,
            # Expense without foreign currency but analytic account.
            'product_id': self.product_a.id,
            'price_unit': 1000.0,
        })
        Expense = self.env['hr.expense'].with_user(user)
        views = Expense.get_views([(False, 'list'), (False, 'form')])
        self.assertIn('list', views['views'])
        self.assertIn('form', views['views'])
        dashboard = Expense.get_expense_dashboard([])
        self.assertEqual(dashboard['draft']['amount'], expense.total_amount_currency)
        records = Expense.web_search_read(
            [('name', '=', 'First Expense for employee')],
            {'name': {}, 'state': {}},
        )['records']
        self.assertEqual([r['id'] for r in records], [expense.id])

        expense_form = Form(expense.with_user(user))
        self.assertEqual(expense_form.name, 'First Expense for employee')
        expense.with_user(user).action_submit()
        self.assertRecordValues(expense, [{'state': 'submitted'}])

    def test_expense_team_approver_cant_approve_expense_of_employee_he_does_not_manage(self):
        another_standard_user = new_test_user(self.env, login='another_standard_user', groups='base.group_user')
        another_standard_user_team_approver = new_test_user(self.env, login='another_standard_user_manager', groups='base.group_user,hr_expense.group_hr_expense_team_approver')

        another_employee = self.env['hr.employee'].sudo().create({
            'name': 'another_employee',
            'user_id': another_standard_user.id,
            'work_contact_id': another_standard_user.partner_id.id,
            'expense_manager_id': self.expense_user_manager.id,
        }).sudo(False)

        expense = self.env['hr.expense'].with_user(another_standard_user).create({
            'name': "Superboy costume washing",
            'employee_id': another_employee.id,
            'product_id': self.product_a.id,
            'quantity': 1,
            'price_unit': 1,
        })
        expense.with_user(another_standard_user).action_submit()
        with self.assertRaises(AccessError):
            expense.with_user(another_standard_user_team_approver).action_approve()

    def test_expense_create_and_post_message_on_submitted_and_approved(self):
        """ Test that different users can post (or not) a message and an attachment when the expense is submitted.
        The employee can delete attachments in draft, and the managers until the expense is approved.
        Once it's approved, attachments can still be added, but only someone using sudo should be able to delete
        """

        standard_user = self.expense_user_employee
        another_standard_user = new_test_user(self.env, login='another_standard_user', groups='base.group_user')
        standard_user_manager = self.expense_user_manager
        admin_user = self.expense_user_manager_2
        admin_user.group_ids |= self.env.ref('base.group_system')
        admin_user.company_ids |= self.env.companies

        expense = self.env['hr.expense'].with_user(standard_user).create({
            'name': "Superboy costume washing",
            'employee_id': self.expense_employee.id,
            'product_id': self.product_a.id,
            'quantity': 1,
        })

        expense.with_user(standard_user).action_submit()

        expense.with_user(standard_user).message_post(body="Standard user posts a message on his own expense.")
        with self.assertRaises(AccessError):
            expense.with_user(another_standard_user).message_post(body="Another standard user tries to post a message on the expense.")
        expense.with_user(standard_user_manager).message_post(body="Manager user posts a message on the expense.")
        expense.with_user(admin_user).message_post(body="Admin user posts a message on the expense.")

        self.assertEqual(len(expense.message_ids), 3)

        # When testing for uploading the attachments, we can't simulate it through a tour as using inputFiles isn't possible
        # with a AttachDocumentWidget since the input isn't added to the DOM.

        # User that created the expense should be able to upload an attachment on the expense.
        # But he shouldn't be able to delete it once it's submitted
        self.authenticate(standard_user.login, standard_user.login)
        user_response = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('salut.txt', b"Salut !\n", 'text/plain')},
        )
        expense.with_user(standard_user).attach_document(attachment_ids=[attachment['id'] for attachment in user_response.json()])
        self.assertEqual(user_response.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 1)
        self.assertEqual(expense.message_main_attachment_id.id, user_response.json()[0]['id'])

        with self.assertRaises(UserError):
            expense.with_user(standard_user).attachment_ids.unlink()
        with mute_logger('odoo.http'):  # To avoid logging the AccessError raised when trying to delete the attachment.
            delete_response = self.url_open(
                "/mail/attachment/delete",
                json={'params': {'access_token_by_attachment_id': {user_response.json()[0]['id']: None}}},
            )
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()['error']['data']['message'], "You can't delete attachments from an expense you can no longer edit.")
        self.assertEqual(len(expense.attachment_ids), 1)

        # User without any access to the expense shouldn't be able to upload an attachment on the expense.
        self.authenticate(another_standard_user.login, another_standard_user.login)
        with mute_logger('odoo.addons.web.controllers.binary'):  # To avoid logging the AccessError raised when trying to upload the attachment.
            response = self.url_open(
                "/web/binary/upload_attachment",
                {
                    'csrf_token': self.csrf_token(),
                    'id': expense.id,
                    'model': 'hr.expense',
                },
                files={'ufile': ('fail.txt', b"Fail\n", 'text/plain')},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]['error'], 'You are not allowed to upload an attachment here.')
        self.assertEqual(len(expense.attachment_ids), 1)  # No new attachment
        self.assertEqual(expense.message_main_attachment_id.id, user_response.json()[0]['id'])

        # The manager should be able to upload and delete an attachment on the expense.
        self.authenticate(standard_user_manager.login, standard_user_manager.login)
        manager_response = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('manager.txt', b"Manager\n", 'text/plain')},
        )
        expense.with_user(standard_user_manager).attach_document(attachment_ids=[attachment['id'] for attachment in manager_response.json()])
        self.assertEqual(manager_response.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 2)
        self.assertEqual(expense.message_main_attachment_id.id, manager_response.json()[0]['id'])

        manager_attachment = expense.attachment_ids.filtered(lambda a: a.create_uid == standard_user_manager)
        manager_attachment.with_user(standard_user_manager).unlink()
        self.assertEqual(len(expense.attachment_ids), 1)

        # The admin should be able to upload and delete an attachment on the expense.
        self.authenticate(admin_user.login, admin_user.login)
        admin_response = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('admin.txt', b"Admin\n", 'text/plain')},
        )
        expense.with_user(admin_user).attach_document(attachment_ids=[attachment['id'] for attachment in admin_response.json()])
        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 2)
        self.assertEqual(expense.message_main_attachment_id.id, admin_response.json()[0]['id'])

        admin_attachment = expense.attachment_ids.filtered(lambda a: a.create_uid == admin_user)
        admin_attachment.with_user(admin_user).unlink()
        self.assertEqual(len(expense.attachment_ids), 1)

        expense.with_user(standard_user_manager).action_approve()

        # Once the expense is approved, receipts can still be uploaded, but nobody should be able to delete them except someone with sudo.
        self.authenticate(standard_user.login, standard_user.login)
        with self.assertRaises(UserError):
            expense.with_user(standard_user).attachment_ids.unlink()
        user_response_after_approval = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('salut2.txt', b"Salut 2 !\n", 'text/plain')},
        )
        expense.with_user(standard_user).attach_document(attachment_ids=[attachment['id'] for attachment in user_response_after_approval.json()])
        self.assertEqual(user_response_after_approval.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 2)
        self.assertEqual(expense.message_main_attachment_id.id, user_response_after_approval.json()[0]['id'])

        self.authenticate(standard_user_manager.login, standard_user_manager.login)
        with self.assertRaises(UserError):
            expense.with_user(standard_user_manager).attachment_ids.unlink()
        with mute_logger('odoo.http'):  # To avoid logging the AccessError raised when trying to delete the attachment.
            delete_response = self.url_open(
                "/mail/attachment/delete",
                json={'params': {'access_token_by_attachment_id': {user_response_after_approval.json()[0]['id']: None}}},
            )
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()['error']['data']['message'], "You can't delete attachments from an expense you can no longer edit.")
        self.assertEqual(len(expense.attachment_ids), 2)
        with self.assertRaises(UserError):  # Detaching them from the expense is the same as deleting them
            expense.with_user(standard_user_manager).attachment_ids = [Command.clear()]

        manager_response_after_approval = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('manager2.txt', b"Manager 2\n", 'text/plain')},
        )
        expense.with_user(standard_user_manager).attach_document(attachment_ids=[attachment['id'] for attachment in manager_response_after_approval.json()])
        self.assertEqual(manager_response_after_approval.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 3)
        self.assertEqual(expense.message_main_attachment_id.id, manager_response_after_approval.json()[0]['id'])

        self.authenticate(admin_user.login, admin_user.login)
        admin_response_after_approval = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('admin2.txt', b"Admin 2\n", 'text/plain')},
        )
        expense.with_user(admin_user).attach_document(attachment_ids=[attachment['id'] for attachment in admin_response_after_approval.json()])
        self.assertEqual(admin_response_after_approval.status_code, 200)
        self.assertEqual(len(expense.attachment_ids), 4)
        self.assertEqual(expense.message_main_attachment_id.id, admin_response_after_approval.json()[0]['id'])

        # If really needed, sudo should always be able to delete the attachments
        expense.attachment_ids.sudo().unlink()
        self.assertEqual(len(expense.attachment_ids), 0)

        # In draft, the employee can still delete a receipt through the mail route
        draft_expense = self.env['hr.expense'].with_user(standard_user).create({
            'name': "Superboy cape washing",
            'employee_id': self.expense_employee.id,
            'product_id': self.product_a.id,
            'quantity': 1,
        })
        self.authenticate(standard_user.login, standard_user.login)
        draft_response = self.url_open(
            "/web/binary/upload_attachment",
            {
                'csrf_token': self.csrf_token(),
                'id': draft_expense.id,
                'model': 'hr.expense',
            },
            files={'ufile': ('draft.txt', b"Draft\n", 'text/plain')},
        )
        draft_expense.with_user(standard_user).attach_document(attachment_ids=[attachment['id'] for attachment in draft_response.json()])
        self.assertEqual(draft_response.status_code, 200)
        self.assertEqual(len(draft_expense.attachment_ids), 1)

        delete_response = self.url_open(
            "/mail/attachment/delete",
            json={'params': {'access_token_by_attachment_id': {draft_response.json()[0]['id']: None}}},
        )
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(len(draft_expense.attachment_ids), 0)

    def test_expense_filter(self):
        """ Tests '_search_filter_for_expense' domain filtering per user role.
            - Expense Manager: Sees all employees across the company.
            - Team Approver: Sees only themselves and their direct reports.
            - Base Employee: Sees only their own employee record.
        """
        hr_admin_user = new_test_user(self.env, login='hr_admin_user', groups='base.group_user,hr.group_hr_user')
        Employee = self.env['hr.employee'].with_user(hr_admin_user)
        approver_user = new_test_user(self.env, login='approver_user', groups='base.group_user,hr_expense.group_hr_expense_team_approver')
        approver_employee = Employee.create({'name': 'approver_emp', 'user_id': approver_user.id})
        subordinate_employee = Employee.create({'name': 'subordinate_emp', 'parent_id': approver_employee.id})

        base_user = new_test_user(self.env, login='base_user', groups='base.group_user')
        base_employee = Employee.create({'name': 'base_emp', 'user_id': base_user.id})

        test_cases = [
            ('Expense Manager', self.expense_user_manager, self.expense_employee + base_employee + approver_employee + subordinate_employee),
            ('Team Approver', approver_user, approver_employee + subordinate_employee),
            ('Base Employee', base_user, base_employee),
        ]

        for case_name, user, expected_employees in test_cases:
            with self.subTest(case_name=case_name):
                employees = self.env['hr.employee'].with_user(user).search([('filter_for_expense', '=', True)])
                self.assertEqual(employees, expected_employees)

    def test_expense_create_without_employee_in_current_company(self):
        """ A user whose employee belongs to another company than the current one must be able
            to open a new expense and switch its company to retrieve their employee.
        """
        company_1 = self.env.company
        company_2 = self.company_2
        user = new_test_user(
            self.env,
            login='team_approver_company_1',
            groups='base.group_user,base.group_multi_company,hr_expense.group_hr_expense_team_approver',
            company_id=company_1.id,
            company_ids=[Command.set((company_1 + company_2).ids)],
        )
        employee = self.env['hr.employee'].sudo().create({
            'name': 'team_approver_company_1',
            'user_id': user.id,
            'company_id': company_1.id,
        })

        expense_form = Form(self.env['hr.expense'].with_user(user).with_context(allowed_company_ids=(company_2 + company_1).ids))
        self.assertFalse(expense_form.employee_id)
        self.assertTrue(expense_form.is_editable)
        expense_form.company_id = company_1
        self.assertEqual(expense_form.employee_id, employee)
        self.assertTrue(expense_form.is_editable)

    def test_expense_approver_cannot_edit_own_submitted_expense(self):
        """ The approver and the analytics of a submitted expense are locked for its employee, analytic rights or not """
        approver = new_test_user(
            self.env,
            login='approver_analytic',
            groups='base.group_user,hr_expense.group_hr_expense_team_approver,analytic.group_analytic_accounting',
        )
        employee = self.env['hr.employee'].sudo().create({
            'name': 'approver_analytic',
            'user_id': approver.id,
            'work_contact_id': approver.partner_id.id,
            'expense_manager_id': self.expense_user_manager.id,
        })
        expense = self.create_expenses({'name': 'Own expense of an approver', 'employee_id': employee.id}).with_user(approver)
        expense.action_submit()
        self.assertRecordValues(expense, [{'state': 'submitted', 'is_editable': False}])

        with self.assertRaises(UserError):
            expense.manager_id = approver
        with self.assertRaises(UserError):
            expense.analytic_distribution = {str(self.analytic_account_1.id): 100}
