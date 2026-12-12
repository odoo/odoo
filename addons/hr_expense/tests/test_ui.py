from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from odoo.addons.hr_expense.tests.common import TestExpenseCommon


@tagged('-at_install', 'post_install')
class TestUi(TestExpenseCommon):
    _test_user_groups = None  # FIXME list needed groups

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
