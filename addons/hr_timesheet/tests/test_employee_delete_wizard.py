from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.hr_timesheet.tests.test_timesheet import TestCommonTimesheet


@tagged('post_install', '-at_install')
class TestEmployeeDeleteWizard(TestCommonTimesheet):
    """ Deleting an employee goes through a wizard which refuses the deletion as long as
        the employee has timesheets, and offers to archive the employee instead.
    """

    def _open_wizard(self, employees, user):
        action = employees.with_user(user).action_unlink_wizard()
        self.assertEqual(action['res_model'], 'hr.employee.delete.wizard')
        return self.env['hr.employee.delete.wizard'].browse(action['res_id'])

    def test_delete_employee_without_timesheet(self):
        wizard = self._open_wizard(self.empl_employee2, self.user_manager)
        self.assertFalse(wizard.has_timesheet)
        self.assertTrue(wizard.has_active_employee)

        wizard.action_confirm_delete()
        self.assertFalse(self.empl_employee2.exists(), "The employee should have been deleted")

    def test_archive_employee_with_timesheet(self):
        wizard = self._open_wizard(self.empl_employee, self.user_manager)
        self.assertTrue(wizard.has_timesheet)
        self.assertTrue(wizard.has_active_employee)

        wizard.action_archive()
        self.assertFalse(self.empl_employee.active, "The employee should have been archived")
        self.assertTrue(self.timesheet.exists(), "The timesheets of the employee should be kept")

    def test_delete_archived_employee_with_timesheet_as_approver(self):
        """ Once the employee is archived, the only way out is to delete their timesheets,
            so the wizard gives the approver a way to reach them.
        """
        self.empl_employee.action_archive()
        wizard = self._open_wizard(self.empl_employee, self.user_manager)
        self.assertTrue(wizard.has_timesheet)
        self.assertFalse(wizard.has_active_employee)

        action = wizard.action_open_timesheets()
        self.assertEqual(
            self.env['account.analytic.line'].search(action['domain']), self.timesheet,
            "The action should list the timesheets of the archived employee")

    def test_delete_archived_employee_with_timesheet_without_approval_rights(self):
        user_hr = new_test_user(
            self.env, 'user_hr',
            groups='hr.group_hr_manager,hr_timesheet.group_hr_timesheet_user',
        )
        self.empl_employee.action_archive()
        with self.assertRaises(UserError):
            self.empl_employee.with_user(user_hr).action_unlink_wizard()

    def _setup_report_timesheet(self):
        self.subtask = self.env['project.task'].create({
            'name': 'Sub Task One',
            'project_id': self.project_customer.id,
            'parent_id': self.task1.id,
        })
        self.timesheet_task1, self.timesheet_subtask, self.timesheet_project = self.env['account.analytic.line'].create([{
            'name': 'Timesheet on the task',
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'unit_amount': 3.0,
            'employee_id': self.empl_employee.id,
        }, {
            'name': 'Timesheet on the sub-task',
            'project_id': self.project_customer.id,
            'task_id': self.subtask.id,
            'unit_amount': 2.0,
            'employee_id': self.empl_employee.id,
        }, {
            'name': 'Timesheet on the project',
            'project_id': self.project_customer.id,
            'unit_amount': 1.0,
            'employee_id': self.empl_employee.id,
        }])

    def _render_report(self, report_xml_id, records):
        return self.env['ir.actions.report']._render_qweb_html(report_xml_id, records.ids)[0].decode()

    def test_report_from_task(self):
        """ The report printed from a task contains its timesheets and the ones of its sub-tasks. """
        self._setup_report_timesheet()
        report = self._render_report('hr_timesheet.timesheet_report_task', self.task1)
        self.assertIn(self.task1.name, report)
        self.assertIn('Timesheet on the task', report)
        self.assertIn(self.subtask.name, report)
        self.assertIn('Timesheet on the sub-task', report)
        self.assertNotIn('Timesheet on the project', report)

    def _setup_quick_create(self):
        self.project_customer.write({'allow_timesheets': True})

    def test_create_task_with_valid_expressions(self):
        # tuple format = (display name, [expected name, expected tags count, expected users count, expected priority, expected planned hours])
        self._setup_quick_create()
        valid_expressions = {
            'task A 30H 2.5h #tag1 @user_employee2 2H #tag2 @user_employee 5h !': ('task A', 2, 2, "1", 39.5),
            'task A 30.H 2.h 1H #tag2 ! @user_employee ! @user_employee2 2.13h !': ('task A 30.H 2.h', 1, 2, "1", 3.13),
        }

        for expression, values in valid_expressions.items():
            task_form = Form(self.env['project.task'].with_context({'default_project_id': self.project_customer.id}), view="project.quick_create_task_form")
            task_form.display_name = expression
            task = task_form.save()
            results = (task.name, len(task.tag_ids), len(task.user_ids), task.priority, task.allocated_hours)
            self.assertEqual(results, values)

    def test_delete_employees_of_which_only_one_has_timesheets(self):
        employees = self.empl_employee | self.empl_employee2
        wizard = self._open_wizard(employees, self.user_manager)
        self.assertTrue(wizard.has_timesheet, "One of the employees has a timesheet")

        wizard.action_archive()
        self.assertFalse(employees.filtered('active'), "Both employees should have been archived")
