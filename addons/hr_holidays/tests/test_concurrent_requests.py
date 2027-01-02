# Part of Odoo. See LICENSE file for full copyright and licensing details.

import psycopg2.errors

from odoo import SUPERUSER_ID, api
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestConcurrentRequests(TransactionCase):

    def test_requests_from_two_transactions(self):
        """When two transactions request time off for the same employee, the second one is refused by the database.
        Once it is retried, it gets the error of the normal checks: the overlap when both request the same day, the
        missing allocation when both request the last day of the balance."""
        # The two transactions only see committed records, so this test commits on its own cursors and cleans up.
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            work_entry_type = env['hr.work.entry.type'].create({
                'name': "Concurrent",
                'code': "CONCURRENT",
                'count_as': 'absence',
                'requires_allocation': True,
                'leave_validation_type': 'no_validation',
                'time_off_selectable': True,
            })
            employees = env['hr.employee'].create([
                {'name': "Same day", 'date_version': '2024-01-01'},
                {'name': "Last day", 'date_version': '2024-01-01'},
            ])
            env['hr.leave.allocation'].create([{
                'name': "Allocation",
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'number_of_days': number_of_days,
                'date_from': '2024-01-01',
                'date_to': '2024-12-31',
            } for employee, number_of_days in zip(employees, (5, 1))]).action_approve()
        self.addCleanup(self._delete_records, employees.ids, work_entry_type.id)

        for employee_id, first_day, second_day, error in (
            (employees[0].id, '2024-02-05', '2024-02-05', "already booked time off"),
            (employees[1].id, '2024-02-05', '2024-02-06', "does not have a valid allocation"),
        ):
            first_vals, second_vals = ({
                'employee_id': employee_id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': day,
                'request_date_to': day,
            } for day in (first_day, second_day))
            with self.subTest(error=error), self.registry.cursor() as late_cr:
                late_env = api.Environment(late_cr, SUPERUSER_ID, {})
                late_env['hr.employee'].browse(employee_id).name  # the transaction starts here

                with self.registry.cursor() as cr:
                    api.Environment(cr, SUPERUSER_ID, {})['hr.leave'].create(first_vals)

                with self.assertRaises(psycopg2.errors.SerializationFailure):
                    late_env['hr.leave'].create(second_vals)
                late_cr.rollback()
                with self.assertRaisesRegex(ValidationError, error):
                    late_env['hr.leave'].create(second_vals)
                late_cr.rollback()

    def _delete_records(self, employee_ids, work_entry_type_id):
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            for model in ('hr.leave', 'hr.leave.allocation'):
                records = env[model].search([('employee_id', 'in', employee_ids)])
                records.action_refuse()
                records.unlink()
            env['hr.employee'].browse(employee_ids).unlink()
            env['hr.work.entry.type'].browse(work_entry_type_id).unlink()
