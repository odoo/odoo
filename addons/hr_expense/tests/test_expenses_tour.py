# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import Form, tagged

from odoo.addons.hr.tests.test_utils import get_admin_employee
from odoo.addons.hr_expense.tests.common import TestExpenseCommon, account_less_only


@tagged('post_install', '-at_install')
class TestExpensesTour(TestExpenseCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_employee = get_admin_employee(cls.env(user=cls.env.ref('base.user_admin')))

    def test_tour_expenses(self):
        admin_user = self.env.ref('base.user_admin')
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
