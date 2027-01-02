# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo.tests import tagged
from odoo.addons.hr_timesheet.tests.test_timesheet import TestCommonTimesheet


@tagged('post_install', '-at_install')
class TestTimesheetAttendance(TestCommonTimesheet):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['hr.attendance'].create({
            'employee_id': cls.empl_employee.id,
            'check_in': datetime(2022, 2, 9, 8, 0), # Wednesday
            'check_out': datetime(2022, 2, 9, 16, 0),
        })

    def test_timesheet_attendance_report(self):
        self.env['account.analytic.line'].with_user(self.user_employee).create({
            'name': 'Test timesheet 1',
            'project_id': self.project_customer.id,
            'unit_amount': 6.0,
            'date': date(2022, 2, 9),
        })
        total_timesheet, total_attendance = self.env['hr.timesheet.attendance.report']._read_group(
            [('employee_id', '=', self.empl_employee.id), ('date', '=', date(2022, 2, 9))],
            aggregates=['total_timesheet:sum', 'total_attendance:sum'],
        )[0]
        self.assertEqual(total_timesheet, 6.0, "Total timesheet in report should be 4.0")
        self.assertEqual(total_attendance, 8.0, "Total attendance in report should be 8.0")
        self.assertEqual(total_attendance - total_timesheet, 2)

    def test_timesheet_attendance_report_costs(self):
        """ The costs of the report are the time (timesheeted, attended, and the
            difference between both) multiplied by the hourly cost of the employee.
        """
        self.empl_employee.hourly_cost = 10.0
        self.env['account.analytic.line'].with_user(self.user_employee).create({
            'name': 'Test timesheet 1',
            'project_id': self.project_customer.id,
            'unit_amount': 6.0,
            'date': datetime(2022, 2, 9),
        })
        self.env.flush_all()
        timesheets_cost, attendance_cost, cost_difference = self.env['hr.timesheet.attendance.report']._read_group(
            [('employee_id', '=', self.empl_employee.id), ('date', '=', date(2022, 2, 9))],
            aggregates=['timesheets_cost:sum', 'attendance_cost:sum', 'cost_difference:sum'],
        )[0]
        self.assertEqual(timesheets_cost, 60.0, "6 timesheeted hours at a cost of 10/hour")
        self.assertEqual(attendance_cost, 80.0, "8 attended hours at a cost of 10/hour")
        self.assertEqual(cost_difference, 20.0, "The 2 hours of difference at a cost of 10/hour")
        self.assertEqual(attendance_cost - timesheets_cost, cost_difference)

    def test_timesheet_attendance_report_costs_at_date(self):
        """ Each day of the report is valued with the hourly cost of the employee on that day. """
        self.empl_employee.version_id.date_version = '2022-01-01'
        self.empl_employee.hourly_cost = 10.0
        self.empl_employee.create_version({'date_version': '2022-02-10', 'hourly_cost': 20.0})
        self.env['hr.attendance'].create({
            'employee_id': self.empl_employee.id,
            'check_in': datetime(2022, 2, 10, 8, 0),  # Thursday
            'check_out': datetime(2022, 2, 10, 16, 0),
        })
        self.env['account.analytic.line'].with_user(self.user_employee).create([{
            'name': 'Test timesheet',
            'project_id': self.project_customer.id,
            'unit_amount': 6.0,
            'date': timesheet_date,
        } for timesheet_date in (date(2022, 2, 9), date(2022, 2, 10))])
        self.env.flush_all()
        report_lines = self.env['hr.timesheet.attendance.report']._read_group(
            [('employee_id', '=', self.empl_employee.id), ('date', 'in', [date(2022, 2, 9), date(2022, 2, 10)])],
            groupby=['date:day'],
            aggregates=['timesheets_cost:sum', 'attendance_cost:sum', 'cost_difference:sum'],
            order='date:day',
        )
        self.assertEqual([costs for _day, *costs in report_lines], [
            [60.0, 80.0, 20.0],  # 6 timesheeted and 8 attended hours at 10/hour
            [120.0, 160.0, 40.0],  # same hours at 20/hour
        ])
