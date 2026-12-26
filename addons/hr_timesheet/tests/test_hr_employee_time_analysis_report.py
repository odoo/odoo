# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import new_test_user, tagged

from odoo.addons.hr_timesheet.tests.test_timesheet import TestCommonTimesheet


@tagged('post_install', '-at_install')
class TestHrEmployeeTimeAnalysisReport(TestCommonTimesheet):
    """ Check the Employee Time Analysis report: who can access it, and that it sums
        the time spent of the timesheets per employee and per day.
    """
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_internal = new_test_user(cls.env,
                                    login='internal_no_timesheet',
                                    groups='base.group_user')
        cls.report_menu = cls.env.ref('hr_timesheet.menu_hr_employee_time_analysis_report')
        cls.day_1 = date(2026, 12, 11)  # Friday
        cls.day_2 = date(2026, 12, 14)  # Monday
        cls.timesheet_day_1_task, cls.timesheet_day_1_project, cls.timesheet_day_2 = cls.env['account.analytic.line'].create([{
            'name': 'Day 1 - task of Project X',
            'project_id': cls.project_customer.id,
            'task_id': cls.task1.id,
            'employee_id': cls.empl_employee.id,
            'date': cls.day_1,
            'unit_amount': 1.5,
        }, {
            'name': 'Day 1 - other project',
            'project_id': cls.project.id,
            'employee_id': cls.empl_employee.id,
            'date': cls.day_1,
            'unit_amount': 2.0,
        }, {
            'name': 'Day 2 - task of Project X',
            'project_id': cls.project_customer.id,
            'task_id': cls.task1.id,
            'employee_id': cls.empl_employee.id,
            'date': cls.day_2,
            'unit_amount': 3.0,
        }])

    def _is_menu_visible(self, user):
        return self.report_menu.id in self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()

    def test_report_not_accessible_to_regular_users(self):
        """ Users without the 'Timesheets: User: all timesheets' rights must not access
        the Employee Time Analysis report.

        Scenario:
        1. Take an internal user without any Timesheets rights, and a user with
            'Timesheets: User: own timesheets only'.
        2. For each of them, check the read access on the report model, search the
            report, and compute the visible menus.
        3. Each user has no read access on hr.employee.time.analysis.report;
        4. Searching the report raises an AccessError;
        5. The Employee Time Analysis menu is not visible.
        """
        for user in (self.user_internal, self.user_employee):
            Report = self.env['hr.employee.time.analysis.report'].with_user(user)
            self.assertFalse(Report.has_access('read'),
                            f"{user.login} must not read the report without 'All Timesheets' rights.")
            self.assertRaises(AccessError, Report.search, [])
            self.assertFalse(self._is_menu_visible(user),
                            f"The report menu must be hidden for {user.login}.")

    def test_report_accessible_to_timesheet_approvers_and_managers(self):
        """ Users with 'Timesheets: User: all timesheets' rights, or a group implying
        them, must access the Employee Time Analysis report, without any
        Employees rights.
        Kind of mirrors the previous test.
        Scenario:
        1. Take a user with 'Timesheets: User: all timesheets' (no Employees rights),
            and a user with 'Timesheets: Administrator'.
        2. For each of them, check the read access on the report model, search the
            report, and compute the visible menus.
        3. Each user has read access on hr.employee.time.analysis.report;
        4. Searching the report does not raise and returns lines;
        5. The Employee Time Analysis menu is visible.
        """
        for user in (self.user_approver, self.user_manager):
            Report = self.env['hr.employee.time.analysis.report'].with_user(user)
            self.assertTrue(Report.has_access('read'),
                            f"{user.login} must be able to read the report with 'All Timesheets' rights.")
            self.assertTrue(Report.search([]),
                            f"{user.login} must see report lines.")
            self.assertTrue(self._is_menu_visible(user),
                            f"The report menu must be visible to {user.login}.")

    def test_actual_time_aggregated_per_employee_and_date(self):
        """ The report must sum the time spent of all the timesheets of an employee
        on a given day into a single line, whatever the project or task.

        Scenario:
        1. For one employee, log 2 timesheets on the same day on two different
            projects (e.g. 1.5h and 2h), and 1 timesheet on another day (e.g. 3h).
        2. Read the report lines of this employee.
        3. There is exactly one line per (employee, date): 2 lines;
        4. The actual time of the first day must be the sum of its timesheets (3.5h);
        5. The actual time of the second day must be 3h;
        6. The total actual time of the employee (read_group) must be 6.5h.
        """
        domain = [
            ('employee_id', '=', self.empl_employee.id),
            ('date', 'in', [self.day_1, self.day_2]),
        ]
        lines = self.env['hr.employee.time.analysis.report'].search(domain)

        self.assertEqual(len(lines), 2, "There must be exactly one report line per employee and day.")
        actual_time_per_day = {line.date: line.actual_time for line in lines}
        self.assertEqual(actual_time_per_day[self.day_1], 3.5,
                         "The actual time of a day must be the sum of its timesheets, whatever the project.")
        self.assertEqual(actual_time_per_day[self.day_2], 3.0,
                         "The actual time of the second day must only include its own timesheet.")

        [(total_actual_time,)] = self.env['hr.employee.time.analysis.report']._read_group(
            domain, aggregates=['actual_time:sum'],
        )
        self.assertEqual(total_actual_time, 6.5, "The total actual time of the employee must sum all its days.")

    def test_actual_time_ignores_non_timesheet_analytic_lines(self):
        """ Only timesheets (analytic lines with a project and an employee) must be
        counted in the actual time.

        Scenario:
        1. For one employee, log a timesheet on a project (e.g. 2h).
        2. Create, on the same day, an analytic line without project (e.g. 5h),
            then an analytic line without employee.
        3. Read the report.
        4. The actual time of the employee for that day must be 2h ;
        5. No report line exists without employee.
        """
        self.env['account.analytic.line'].create([{
            'name': 'Non-timesheet line of the employee',
            'auto_account_id': self.analytic_account.id,
            'employee_id': self.empl_employee.id,
            'date': self.day_1,
            'unit_amount': 5.0,
        }, {
            'name': 'Non-timesheet line, without employee',
            'auto_account_id': self.analytic_account.id,
            'date': self.day_1,
            'unit_amount': 7.0,
        }])
        Report = self.env['hr.employee.time.analysis.report']

        line = Report.search([('employee_id', '=', self.empl_employee.id), ('date', '=', self.day_1)])
        self.assertEqual(line.actual_time, 3.5,
                        "Analytic lines without project must not be counted in the actual time.")
        self.assertFalse(Report.search([('employee_id', '=', False)]),
                        "The report must not contain lines without employee.")

    def test_report_restricted_to_allowed_companies(self):
        """ Users must only see the report lines of the companies selected in their
        company switcher (multi-company restriction).

        Scenario:
        1. Create a second company, with an employee and a project.
        2. Log a timesheet in each company.
        3. As an approver allowed in both companies, read the report with only the
            first company active, then with both companies active.
        4. with one active company, only the lines of that company are returned;
        5. with both companies active, the lines of both companies are returned.
        """
        company_a = self.env.company
        company_b = self.env['res.company'].create({'name': 'Company B'})
        employee_b = self.env['hr.employee'].create({
            'name': 'Employee of Company B',
            'company_id': company_b.id,
        })
        project_b = self.env['project.project'].create({
            'name': 'Project of Company B',
            'company_id': company_b.id,
            'allow_timesheets': True,
        })
        self.env['account.analytic.line'].create({
            'name': 'Timesheet in Company B',
            'project_id': project_b.id,
            'employee_id': employee_b.id,
            'date': self.day_1,
            'unit_amount': 4.0,
        })
        self.user_approver.company_ids = [Command.link(company_b.id)]
        Report = self.env['hr.employee.time.analysis.report'].with_user(self.user_approver)
        domain = [('date', '=', self.day_1)]

        lines = Report.with_context(allowed_company_ids=company_a.ids).search(domain)
        self.assertEqual(lines.company_id, company_a,
                        "With only Company A active, only its report lines must be returned.")

        lines = Report.with_context(allowed_company_ids=(company_a + company_b).ids).search(domain)
        self.assertEqual(lines.company_id, company_a + company_b,
                        "With both companies active, the report lines of both companies must be returned.")

    def test_department_and_manager_from_current_employee_version(self):
        """ The report must show the department and the manager currently set ON
        THE EMPLOYEE, including for the days logged before they were set (and not the
        values stored on the timesheets at the time they were logged).

        Scenario:
        1. Take an employee who logged timesheets on two different days.
        2. Afterwards, set a department and a manager on this employee.
        3. Read the report lines of this employee.
        4. All the lines show this department and this manager.
        """
        department = self.env['hr.department'].create({'name': 'Department A'})
        self.empl_employee.write({
            'department_id': department.id,
            'parent_id': self.empl_manager.id,
        })
        lines = self.env['hr.employee.time.analysis.report'].search([
            ('employee_id', '=', self.empl_employee.id),
            ('date', 'in', [self.day_1, self.day_2]),
        ])
        self.assertEqual(len(lines), 2, "The employee must have one report line per day.")
        self.assertEqual(lines.department_id, department,
                         "The report lines must show the current department of the employee.")
        self.assertEqual(lines.manager_id, self.empl_manager,
                         "The report lines must show the current manager of the employee.")
