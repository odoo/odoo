# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import Form, TransactionCase, tagged


@tagged('-at_install', 'post_install')
class TestSalaryDistribution(TransactionCase):

    def test_accounts_added_on_the_employee_share_the_salary(self):
        """Bank accounts added on an employee split the salary into equal percentages summing to 100."""
        employee = self.env['hr.employee'].create({'name': 'Johnny H.'})
        banks = self.env['res.partner.bank'].with_context(default_partner_id=employee.work_contact_id.id)
        with Form(employee) as employee_form:
            for account_number in ('1', '2', '3'):
                with Form(banks) as bank_form:
                    bank_form.account_number = account_number
                employee_form.bank_account_ids.add(bank_form.save())

        self.assertEqual(len(employee.bank_account_ids), 3)
        for bank_account in employee.bank_account_ids:
            distribution = employee.salary_distribution[str(bank_account.id)]
            self.assertTrue(distribution['amount_is_percentage'])
            self.assertAlmostEqual(distribution['amount'], 33.33, delta=0.011)
        self.assertAlmostEqual(sum(distribution['amount'] for distribution in employee.salary_distribution.values()), 100.0)
