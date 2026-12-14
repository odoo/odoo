# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time
from unittest.mock import patch
from datetime import timedelta

from odoo import fields
from odoo.fields import Command
from odoo.tests import tagged, Form, TransactionCase, new_test_user
from odoo.exceptions import AccessError, RedirectWarning, UserError, ValidationError


from odoo.addons.mail.tests.common import MailCase

_SETUP_NO_MAIL_CONTEXT = {
    'mail_create_nolog': True,
    'mail_create_nosubscribe': True,
    'mail_notrack': True,
    'tracking_disable': True,
}


class TestCommonTimesheet(TransactionCase):
    _keep_mail_tracking = False

    @classmethod
    def setUpClass(cls):
        super(TestCommonTimesheet, cls).setUpClass()
        if not cls._keep_mail_tracking and not issubclass(cls, MailCase):
            cls.env = cls.env(context=dict(cls.env.context, **_SETUP_NO_MAIL_CONTEXT))

        cls.env.company.resource_calendar_id = cls.env['resource.calendar'].create({
            'attendance_ids': [
                (0, 0,
                    {
                        'dayofweek': weekday,
                        'hour_from': hour,
                        'hour_to': hour + 4,
                    })
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
            'name': 'Standard 40h/week',
        })

        # Crappy hack to disable the rule from timesheet grid, if it exists
        # The registry doesn't contain the field timesheet_manager_id.
        # but there is an ir.rule about it, crashing during its evaluation
        rule = cls.env.ref('timesheet_grid.hr_timesheet_rule_approver_update', raise_if_not_found=False)
        if rule:
            rule.active = False

        # customer partner
        cls.partner = cls.env['res.partner'].create({
            'name': 'Customer Task',
            'email': 'customer@task.com',
            'phone': '42',
        })

        cls.analytic_plan = (
            cls.env.ref('analytic.analytic_plan_departments', raise_if_not_found=False)
            or cls.env['account.analytic.plan'].create({'name': 'Timesheet Plan Test'})
        )
        cls.analytic_account = cls.env['account.analytic.account'].create({
            'name': 'Analytic Account for Test Customer',
            'partner_id': cls.partner.id,
            'plan_id': cls.analytic_plan.id,
            'code': 'TEST'
        })

        # project and tasks
        cls.project_customer = cls.env['project.project'].create({
            'name': 'Project X',
            'allow_timesheets': True,
            'partner_id': cls.partner.id,
            'account_id': cls.analytic_account.id,
        })
        cls.task1, cls.task2 = cls.env['project.task'].create([
            {
                'name': 'Task One',
                'priority': '0',
                'state': '01_in_progress',
                'project_id': cls.project_customer.id,
                'partner_id': cls.partner.id,
            },
            {
                'name': 'Task Two',
                'priority': '1',
                'state': '1_done',
                'project_id': cls.project_customer.id,
            },
        ])
        # users
        group_user_id = cls.env.ref('hr_timesheet.group_hr_timesheet_user').id
        group_approver_id = cls.env.ref('hr_timesheet.group_hr_timesheet_approver').id
        group_manager_id = cls.env.ref('hr_timesheet.group_timesheet_manager').id
        (
            cls.user_employee,
            cls.user_employee2,
            cls.user_approver,
            cls.user_manager,
        ) = cls.env['res.users'].create([
            {
                'name': 'User Employee',
                'login': 'user_employee',
                'email': 'useremployee@test.com',
                'group_ids': [(6, 0, [group_user_id])],
            },
            {
                'name': 'User Employee 2',
                'login': 'user_employee2',
                'email': 'useremployee2@test.com',
                'group_ids': [(6, 0, [group_user_id])],
            },
            {
                'name': 'User Approver',
                'login': 'user_timesheet_approver',
                'email': 'userapprover@test.com',
                'group_ids': [(6, 0, [group_approver_id])],
            },
            {
                'name': 'User Officer',
                'login': 'user_manager',
                'email': 'usermanager@test.com',
                'group_ids': [(6, 0, [group_manager_id])],
            },
        ])
        # employees
        cls.empl_employee, cls.empl_employee2, cls.empl_manager = cls.env['hr.employee'].create([
            {
                'name': 'User Empl Employee',
                'user_id': cls.user_employee.id,
            },
            {
                'name': 'User Empl Employee 2',
                'user_id': cls.user_employee2.id,
            },
            {
                'name': 'User Empl Officer',
                'user_id': cls.user_manager.id,
            },
        ])
        cls.project = cls.env['project.project'].create({
            'name': 'Test Project',
            'privacy_visibility': 'followers',
            'task_ids': [Command.create({
                'name': 'Test Task',
            })],
        })
        cls.timesheet = cls.env['account.analytic.line'].create({
            'name': 'Test Timesheet',
            'project_id': cls.project.id,
            'task_id': cls.project.task_ids[0].id,
            'employee_id':   cls.empl_employee.id,
        })
        cls.timesheet_manager_no_project_user = new_test_user(
            cls.env,
            login='no_project_user',
            groups='hr_timesheet.group_timesheet_manager'
        )


class TestTimesheet(TestCommonTimesheet):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(
            cls.env.context,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_notrack=True,
            tracking_disable=True,
        ))

    def test_log_timesheet(self):
        """ Test when log timesheet: check analytic account, user and employee are correctly set. """
        Timesheet = self.env['account.analytic.line']
        timesheet_uom = self.project_customer.account_id.company_id.project_time_mode_id
        # employee 1 log some timesheet on task 1
        timesheet1 = Timesheet.with_user(self.user_employee).create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
        })
        self.assertEqual(timesheet1.account_id, self.project_customer.account_id, 'Analytic account should be the same as the project')
        self.assertEqual(timesheet1.employee_id, self.empl_employee, 'Employee should be the one of the current user')
        self.assertEqual(timesheet1.partner_id, self.task1.partner_id, 'Customer of task should be the same of the one set on new timesheet')
        self.assertEqual(timesheet1.product_uom_id, timesheet_uom, "The UoM of the timesheet should be the one set on the company of the analytic account.")

        # employee 1 cannot log timesheet for employee 2
        with self.assertRaises(AccessError):
            timesheet2 = Timesheet.with_user(self.user_employee).create({
                'project_id': self.project_customer.id,
                'task_id': self.task1.id,
                'name': 'a second timesheet but for employee 2',
                'unit_amount': 3,
                'employee_id': self.empl_employee2.id,
            })

        # manager log timesheet for employee 2
        timesheet3 = Timesheet.with_user(self.user_manager).create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'a second timesheet but for employee 2',
            'unit_amount': 7,
            'employee_id': self.empl_employee2.id,
        })
        self.assertEqual(timesheet3.user_id, self.user_employee2, 'Timesheet user should be the one linked to the given employee')
        self.assertEqual(timesheet3.product_uom_id, timesheet_uom, "The UoM of the timesheet 3 should be the one set on the company of the analytic account.")

        # employee 1 log some timesheet on project (no task)
        timesheet4 = Timesheet.with_user(self.user_employee).create({
            'project_id': self.project_customer.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
        })
        self.assertEqual(timesheet4.partner_id, self.project_customer.partner_id, 'Customer of new timesheet should be the same of the one set project (since no task on timesheet)')

    def test_log_access_rights(self):
        """ Test access rights: user can update its own timesheets only, and manager can change all """
        # employee 1 log some timesheet on task 1
        Timesheet = self.env['account.analytic.line']
        timesheet1 = Timesheet.with_user(self.user_employee).create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
        })
        # then employee 2 try to modify it
        with self.assertRaises(AccessError):
            timesheet1.with_user(self.user_employee2).write({
                'name': 'i try to update this timesheet',
                'unit_amount': 2,
            })
        # manager can modify all timesheet
        timesheet1.with_user(self.user_manager).write({
            'unit_amount': 8,
            'employee_id': self.empl_employee2.id,
        })
        self.assertEqual(timesheet1.user_id, self.user_employee2, 'Changing timesheet employee should change the related user')


    def test_create_unlink_project(self):
        """ Check project creation, and if necessary the analytic account generated when project should track time. """
        # create project wihtout tracking time, nor provide AA
        non_tracked_project = self.env['project.project'].create({
            'name': 'Project without timesheet',
            'allow_timesheets': False,
            'partner_id': self.partner.id,
        })
        self.assertFalse(non_tracked_project.account_id, "A non time-tracked project shouldn't generate an analytic account")

        # create a project tracking time
        tracked_project = self.env['project.project'].create({
            'name': 'Project with timesheet',
            'allow_timesheets': True,
            'partner_id': self.partner.id,
        })
        self.assertTrue(tracked_project.account_id, "A time-tracked project should generate an analytic account")
        self.assertTrue(tracked_project.account_id.active, "A time-tracked project should generate an active analytic account")
        self.assertEqual(tracked_project.partner_id, tracked_project.account_id.partner_id, "The generated AA should have the same partner as the project")
        self.assertEqual(tracked_project.name, tracked_project.account_id.name, "The generated AA should have the same name as the project")
        self.assertEqual(tracked_project.account_id.project_count, 1, "The generated AA should be linked to the project")

        # create a project without tracking time, but with analytic account
        analytic_project = self.env['project.project'].create({
            'name': 'Project without timesheet but with AA',
            'allow_timesheets': True,
            'partner_id': self.partner.id,
            'account_id': tracked_project.account_id.id,
        })
        self.assertNotEqual(analytic_project.name, tracked_project.account_id.name, "The name of the associated AA can be different from the project")
        self.assertEqual(tracked_project.account_id.project_count, 2, "The AA should be linked to 2 project")

        # analytic linked to projects containing tasks can not be removed
        task = self.env['project.task'].create({
            'name': 'task in tracked project',
            'project_id': tracked_project.id,
        })
        with self.assertRaises(UserError):
            tracked_project.account_id.unlink()

        # task can be removed, as there is no timesheet
        task.unlink()

        # since both projects linked to the same analytic account are empty (no task), it can be removed
        tracked_project.account_id.unlink()

    def test_transfert_project(self):
        """ Transfert task with timesheet to another project. """
        Timesheet = self.env['account.analytic.line']
        Task = self.env['project.task'].with_context(default_project_id=self.task1.project_id.id)

        # create nested subtasks
        task_child = Task.create({
            'name': 'Task Child',
            'parent_id': self.task1.id,
        })

        task_grandchild = Task.create({
            'name': 'Task Grandchild',
            'parent_id': task_child.id,
        })

        # create a second project
        self.project_customer2 = self.env['project.project'].create({
            'name': 'Project NUMBER DEUX',
            'allow_timesheets': True,
        })
        # employee 1 log some timesheet on task 1 and its subtasks
        Timesheet.create([{
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
            'employee_id': self.empl_employee.id,
        }, {
            'project_id': self.project_customer.id,
            'task_id': task_child.id,
            'name': 'my second timesheet',
            'unit_amount': 4,
            'employee_id': self.empl_employee.id,
        }, {
            'project_id': self.project_customer.id,
            'task_id': task_grandchild.id,
            'name': 'my third timesheet',
            'unit_amount': 4,
            'employee_id': self.empl_employee.id,
        }])

        timesheet_count1 = Timesheet.search_count([('project_id', '=', self.project_customer.id)])
        timesheet_count2 = Timesheet.search_count([('project_id', '=', self.project_customer2.id)])
        self.assertEqual(timesheet_count1, 3, "3 timesheets should be linked to Project1")
        self.assertEqual(timesheet_count2, 0, "No timesheets should be linked to Project2")
        self.assertEqual(len(self.task1.timesheet_ids), 1, "The timesheet should be linked to task1")
        self.assertEqual(len(task_child.timesheet_ids), 1, "The timesheet should be linked to task_child")
        self.assertEqual(len(task_grandchild.timesheet_ids), 1, "The timesheet should be linked to task_grandchild")

        # change project of task 1 from form to trigger onchange
        with Form(self.task1) as task_form:
            task_form.project_id = self.project_customer2

        timesheet_count1 = Timesheet.search_count([('project_id', '=', self.project_customer.id)])
        timesheet_count2 = Timesheet.search_count([('project_id', '=', self.project_customer2.id)])
        self.assertEqual(timesheet_count1, 0, "No timesheets should be linked to Project1")
        self.assertEqual(timesheet_count2, 3, "3 timesheets should be linked to Project2")
        self.assertEqual(len(self.task1.timesheet_ids), 1, "The timesheet still should be linked to task1")
        self.assertEqual(len(task_child.timesheet_ids), 1, "The timesheet still should be linked to task_child")
        self.assertEqual(len(task_grandchild.timesheet_ids), 1, "The timesheet still should be linked to task_grandchild")

        # It is forbidden to unset the project of a task with timesheet
        with self.assertRaises(UserError):
            self.task1.write({
                'project_id': False
            })

    def test_favorite_project_id(self):
        """ Test that user without previous timesheets and without
        access to the internal project has no favorite project. """

        # make internal project accessible to invited internal users only
        self.env.company.internal_project_id.privacy_visibility = 'followers'

        favorite_project = self.env['account.analytic.line'].with_user(self.user_employee)._get_favorite_project_id()
        self.assertFalse(favorite_project, "A user without timesheet and without access to the internal project should have no favorite project.")

    def test_recompute_amount_for_multiple_timesheets(self):
        """ Check that amount is recomputed correctly when setting unit_amount for multiple timesheets at once. """
        Timesheet = self.env['account.analytic.line']
        self.empl_employee.hourly_cost = 5.0
        self.empl_employee2.hourly_cost = 6.0
        # create a timesheet for each employee
        timesheet_1 = Timesheet.with_user(self.user_employee).create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': '/',
            'unit_amount': 1,
        })
        timesheet_2 = Timesheet.with_user(self.user_employee2).create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': '/',
            'unit_amount': 1,
        })
        timesheets = timesheet_1 + timesheet_2

        with self.assertRaises(AccessError):
            # should raise since employee 1 doesn't have the access rights to update employee's 2 timesheet
            timesheets.with_user(self.empl_employee.user_id).write({
                'unit_amount': 2,
            })

        timesheets.with_user(self.user_manager).write({
            'unit_amount': 2,
        })

        # since timesheet costs are different for both employees, we should get different amounts
        self.assertRecordValues(timesheets.with_user(self.user_manager), [{
            'amount': -10.0,
        }, {
            'amount': -12.0,
        }])


    def test_compute_display_name(self):
        self.timesheet.with_user(self.timesheet_manager_no_project_user)._compute_display_name()
        self.assertEqual(
            self.timesheet.display_name,
            "Test Project - Test Task",
            "Display name should be correctly computed without raising AccessError."
        )

    def test_create_timesheet_employee_not_in_company(self):
        ''' ts.employee_id only if the user has an employee in the company or one employee for all companies.
        '''
        # Creating a root analytic plan adds custom fields to the registry.
        self.env.transaction.will_change_registry()
        company_2 = self.add_company('base.test_company')
        company_3 = self.add_company('base.test_company_template')

        analytic_plan = self.env['account.analytic.plan'].create({
            'name': 'Plan Test',
        })
        analytic_account = self.env['account.analytic.account'].create({
            'name': 'Aa Aa',
            'plan_id': analytic_plan.id,
            'company_id': company_3.id,
        })
        project = self.env['project.project'].create({
            'name': 'Aa Project',
            'company_id': company_3.id,
            'account_id': analytic_account.id,
        })
        task = self.env['project.task'].create({
            'name': 'Aa Task',
            'project_id': project.id,
        })

        Timesheet = self.env['account.analytic.line'].with_context(allowed_company_ids=[company_3.id, company_2.id, self.env.company.id])
        timesheet = Timesheet.create({
            'name': 'Timesheet',
            'project_id': project.id,
            'task_id': task.id,
            'unit_amount': 2,
            'user_id': self.user_manager.id,
            'company_id': company_3.id,
        })
        self.assertEqual(timesheet.employee_id, self.user_manager.employee_id, 'As there is a unique employee for this user, it must be found')

        self.env['hr.employee'].with_company(company_2).create({
            'name': 'Employee 2',
            'user_id': self.user_manager.id,
        })
        with self.assertRaises(ValidationError):
            # As there are several employees for this user, but none of them in this company, none must be found
            Timesheet.create({
                'name': 'Timesheet',
                'project_id': project.id,
                'task_id': task.id,
                'unit_amount': 2,
                'user_id': self.user_manager.id,
                'company_id': company_3.id,
            })


    def test_create_timesheet_with_archived_employee(self):
        ''' the timesheet can be created or edited only with an active employee
        '''
        self.empl_employee2.active = False
        batch_vals = {
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'archived employee timesheet',
            'unit_amount': 3,
            'employee_id': self.empl_employee2.id
        }

        self.assertRaises(UserError, self.env['account.analytic.line'].create, batch_vals)

        batch_vals["employee_id"] = self.empl_employee.id
        timesheet = self.env['account.analytic.line'].create(batch_vals)

        with self.assertRaises(UserError):
            timesheet.employee_id = self.empl_employee2

    def test_create_timesheet_with_companyless_analytic_account(self):
        """ This test ensures that a timesheet can be created on an analytic account whose company_id is set to False"""
        self.project_customer.account_id.company_id = False
        timesheet_with_project = self.env['account.analytic.line'].with_user(self.user_employee).create(
            {'unit_amount': 1.0, 'project_id': self.project_customer.id})
        self.assertEqual(timesheet_with_project.product_uom_id, self.project_customer.company_id.project_time_mode_id,
                         "The product_uom_id of the timesheet should be equal to the project's company uom "
                         "if the project's analytic account has no company_id and no task_id is defined in the vals")
        timesheet_with_task = self.env['account.analytic.line'].with_user(self.user_employee).create({
            'unit_amount': 1.0, 'task_id': self.task1.id
        })
        self.assertEqual(timesheet_with_task.product_uom_id, self.task1.company_id.project_time_mode_id,
                         "The product_uom_id of the timesheet should be equal to the task's company uom "
                         "if the project's analytic account has no company_id")
        # Remove the company also on the project to be sure we find a UoM
        self.project_customer.company_id = False
        timesheet_with_project.with_user(self.user_employee).write(
            {'unit_amount': 2.0, 'project_id': self.project_customer.id})
        self.assertEqual(timesheet_with_project.product_uom_id, self.env.company.project_time_mode_id,
                         "The product_uom_id of the timesheet should be equal to the company uom "
                         "if the project's analytic account and the project have no company_id")


    def test_unlink_task_with_timesheet(self):
        self.env['account.analytic.line'].create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'timesheet',
            'unit_amount': 4,
            'employee_id': self.empl_employee.id,
        })
        self.task2.unlink()
        with self.assertRaises(RedirectWarning):
            self.task1.unlink()


    def test_mandatory_plan_timesheet_applicability(self):
        self.env['account.analytic.applicability'].create({
            'business_domain': 'timesheet',
            'applicability': 'mandatory',
            'analytic_plan_id': self.analytic_plan.id,
        })
        with self.assertRaises(ValidationError):
            # The analytic plan 'self.analytic_plan' is mandatory on the project linked to the timesheet
            self.env['account.analytic.line'].create({
                'name': 'Timesheet',
                'unit_amount': 1,
                'project_id': self.project_customer.id,
                'employee_id': self.empl_employee.id,
            })

    def test_timesheet_unactive_analytic_account(self):
        self.analytic_account.active = False
        with self.assertRaises(ValidationError):
            # The account_id given to the timesheet must be active
            self.env['account.analytic.line'].create({
                'name': 'Timesheet',
                'unit_amount': 1,
                'project_id': self.project_customer.id,
                'employee_id': self.empl_employee.id,
            })

    def test_project_update_reflects_task_allocated_hours_and_timesheet(self):
        """
        Check if the project update is according to the project's allocated hours and timesheet.
        Step:
          1) set 10 allocated hours in the project_customer
          2) add timesheet 2 hour in task1
          3) create project update and verfity
          4) repeat step 1 but allocated hour 12
          5) add timesheet 3 hour in task2
          6) repeat step 4
          8) add timesheet 10 hour in task2
          9) repeat step 4
        """
        def create_timesheet(task, hours):
            self.env['account.analytic.line'].create({
                'name': 'Timesheet',
                'task_id': task.id,
                'unit_amount': hours,
                'employee_id': self.empl_employee.id,
            })

        def create_project_update():
            update_form = Form(self.env['project.update'].with_context({'default_project_id': self.project_customer.id}))
            update_form.name = "Test"
            update_project = update_form.save()

            return [update_project.allocated_time, update_project.timesheet_time, update_project.timesheet_percentage]

        self.project_customer.allocated_hours = 10
        create_timesheet(self.task1, 2)
        project_update_vals_list = create_project_update()
        self.assertListEqual(project_update_vals_list, [10, 2, 20])

        self.project_customer.allocated_hours = 12
        create_timesheet(self.task2, 3)
        project_update_vals_list = create_project_update()
        self.assertListEqual(project_update_vals_list, [12, 5, 42])

        create_timesheet(self.task2, 10)
        project_update_vals_list = create_project_update()
        self.assertListEqual(project_update_vals_list, [12, 15, 125])

    def test_calendar_display_name(self):
        timesheet = self.env['account.analytic.line'].create({
            'name': 'Timesheet',
            'unit_amount': 1,
            'project_id': self.project_customer.id,
            'employee_id': self.empl_employee.id,
        })
        self.assertEqual(timesheet.calendar_display_name, f"{self.project_customer.name} (1h)")
        timesheet.unit_amount = 1.5
        timesheet.invalidate_recordset(['calendar_display_name'])
        self.assertEqual(timesheet.calendar_display_name, f"{self.project_customer.name} (1h30)")
        timesheet.unit_amount = 8
        timesheet.company_id.timesheet_encode_uom_id = self.env.ref('uom.product_uom_day')
        timesheet.invalidate_recordset(['calendar_display_name'])
        self.assertEqual(timesheet.calendar_display_name, f"{self.project_customer.name} (1d)")
        timesheet.unit_amount = 12
        timesheet.invalidate_recordset(['calendar_display_name'])
        self.assertEqual(timesheet.calendar_display_name, f"{self.project_customer.name} (1.5d)")

    @freeze_time("2025-10-31 08:00:00")
    def test_multi_create_timesheets_from_calendar(self):
        """
        Simulate creating timesheets using the multi-create feature in the calendar view
        """
        HrTimesheet = self.env['account.analytic.line'].with_context(timesheet_calendar=True)

        timesheet = HrTimesheet.with_user(self.user_manager).create({
            'name': 'Timesheet',
            'task_id': self.task1.id,
            'unit_amount': 1,
        })
        self.assertEqual(timesheet.employee_id, self.user_manager.employee_id)
        self.assertTrue(timesheet, "Timesheet should be created even without an employee")

        timesheet = HrTimesheet.create({
            'project_id': self.project_customer.id,
            'unit_amount': 1,
            'employee_id': self.empl_employee.id,
            'date': '2025-05-26',
        })
        self.assertTrue(timesheet, "The timesheet should be created without errors")
        self.assertEqual(timesheet.employee_id, self.empl_employee)
        self.assertEqual(fields.Date.to_string(timesheet.date), '2025-05-26')

        timesheet = HrTimesheet.create({
            'project_id': self.project_customer.id,
            'unit_amount': 1,
            'employee_id': self.empl_employee.id,
            'date': '2025-05-25',   # Sunday
        })
        self.assertFalse(timesheet, "The timesheet should not get created on a weekend")

        calendar = self.env['resource.calendar'].with_company(self.env.company).create({
            'name': "part time",
            'hours_per_day': 8.0,
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17}),
            ],
        })

        self.empl_employee.resource_calendar_id = calendar
        self.empl_employee2.resource_calendar_id = calendar
        with patch.object(self.env.registry['bus.bus'], '_sendone') as mock_send:
            def create_timesheet_records(days):
                return HrTimesheet.create([{
                    'project_id': self.project_customer.id,
                    'unit_amount': 1,
                    'date': f'2025-05-{day}',
                    'employee_id': employee.id,
                } for day in days for employee in (self.empl_employee, self.empl_employee2)])

            def assert_notification(mock_send, notification_type, message):
                mock_send.assert_called_with(self.env.user, 'simple_notification', {
                    'type': notification_type,
                    'message': message,
                })
                mock_send.reset_mock()

            timesheets = create_timesheet_records(('25', '26', '27'))
            self.assertEqual(len(timesheets), 2)
            self.assertEqual(fields.Date.to_string(timesheets[0].date), '2025-05-26', "The timesheet creation should skip non-working days")
            self.assertEqual(fields.Date.to_string(timesheets[1].date), '2025-05-26', "The timesheet creation should skip non-working days")
            assert_notification(mock_send, 'danger', "Some timesheets were not created: employees aren’t working on the selected days")

            timesheets = create_timesheet_records(('18', '25'))
            self.assertEqual(len(timesheets), 0)
            assert_notification(mock_send, 'danger', "No timesheets created: employees aren’t working on the selected days")

            timesheets = create_timesheet_records(('8', '9'))
            self.assertEqual(len(timesheets), 4)
            assert_notification(mock_send, 'success', "Timesheets successfully created")


    def test_keep_write_account_values_at_timesheet_update(self):
        field_name = self.analytic_plan._column_name()
        analytic_account, another_account = self.env['account.analytic.account'].create([
            {
                'name': 'Analytic Account',
                'partner_id': self.partner.id,
                'plan_id': self.analytic_plan.id,
                'code': 'TEST',
            },
            {
                'name': 'Another Analytic Account',
                'partner_id': self.partner.id,
                'plan_id': self.analytic_plan.id,
                'code': 'TEST2',
            },
        ])

        self.project_customer.write({
            field_name: another_account.id,
        })

        line = self.env['account.analytic.line'].create({
            'name': 'Timesheet',
            'unit_amount': 1,
            'employee_id': self.empl_employee.id,
        })

        line.write({
            'project_id': self.project_customer.id,
            field_name: analytic_account.id
        })
        self.assertEqual(line[field_name].id, analytic_account.id, f"The value of {field_name} shouldn't get overwritten by the project's account")

    def test_split_analytic_dynamic_update(self):
        self.empl_employee.hourly_cost = 10.0
        another_account = self.project.account_id.copy()

        line = self.env['account.analytic.line'].create({
            'name': 'Timesheet',
            'unit_amount': 1,
            'project_id': self.project_customer.id,
            'account_id': self.project.account_id.id,
            'employee_id': self.empl_employee.id,
        })
        self.assertEqual(line.amount, -10)
        line.analytic_distribution = {
            f"{self.project.account_id.id}": 50,
            f"{another_account.id}": 50,
        }
        self.assertEqual(line.amount, -5)  # the line is split in 2

    def test_log_timesheet_with_user_has_two_employees_from_different_companies(self):
        company_2 = self.add_company('base.test_company')
        self.env['hr.employee'].with_company(company_2).create({
            'name': 'Employee 2',
            'user_id': self.user_manager.id,
        })
        timesheet = self.env['account.analytic.line'].create({
            'project_id': self.project.id,
            'user_id': self.user_manager.id,
        })
        self.assertEqual(timesheet.company_id, self.env.company)


    def test_is_project_overtime_filter(self):
        self.project.allocated_hours = 3.0
        self.assertEqual(self.project.remaining_hours, 3.0)
        task_1, task_2 = self.env['project.task'].create([
            {
                'name': 'Task 1',
                'project_id': self.project.id,
            },
            {
                'name': 'Task 2 (done)',
                'project_id': self.project.id,
                'state': '1_done',
            }
        ])
        self.env['account.analytic.line'].create([
            {
                'name': 'Timesheet Task 1',
                'unit_amount': 2.0,
                'project_id': self.project.id,
                'employee_id': self.empl_employee.id,
                'task_id': task_1.id,
            },
            {
                'name': 'Timesheet Task 2 (done)',
                'unit_amount': 2.0,
                'project_id': self.project.id,
                'employee_id': self.empl_employee.id,
                'task_id': task_2.id,
            },
        ])
        self.assertRecordValues(self.project, [{
            'is_project_overtime': True,
            'remaining_hours': -1.0
        }])
        self.project.flush_model()  # Ensures the `project.allocated_hours` is saved in the database
        self.assertIn(
            self.project,
            self.env['project.project'].search([('is_project_overtime', '=', True)])
        )

    def test_timesheet_helpers_coverage(self):
        # Cover account_analytic_line._compute_user_id both branches (with and without employee_id)
        self.env['account.analytic.line'].new({'employee_id': False})._compute_user_id()
        self.env['account.analytic.line'].new({'employee_id': self.empl_employee.id})._compute_user_id()

        # Cover hr_employee._compute_display_name multi-company branch
        company_2 = self.add_company('base.test_company')
        ctx = {'allowed_company_ids': [self.env.company.id, company_2.id]}
        self.empl_employee.with_context(**ctx).invalidate_recordset(['display_name'])
        self.assertTrue(self.empl_employee.with_context(**ctx).display_name)

        # Cover project_task._read_group_select progress:avg
        self.env['project.task']._read_group([], ['project_id'], ['progress:avg'])

        # Cover hr_timesheet & hr_timesheet_attendance ir.ui.menu._load_menus_blacklist
        self.env['ir.ui.menu'].with_user(self.user_manager)._load_menus_blacklist()

    def test_create_timesheet_with_multi_company(self):
        """ Always set the current company in the timesheet, not the employee company """
        company_4 = self.add_company('base.test_company')
        empl_employee, archived_employee = self.env['hr.employee'].with_company(company_4).create([
            {'name': 'Employee 3'},
            {'name': 'Employee 4', 'active': False},
        ])

        Timesheet = self.env['account.analytic.line'].with_context(allowed_company_ids=[company_4.id, self.env.company.id])

        timesheet = Timesheet.create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'my first timesheet',
            'unit_amount': 4,
            'employee_id': empl_employee.id,
        })
        self.assertEqual(timesheet.company_id.id, self.env.company.id)

        with self.assertRaises(UserError, msg="The employee must be active to encode a timesheet"):
            Timesheet.create({
                'project_id': self.project_customer.id,
                'task_id': self.task1.id,
                'name': 'my first timesheet',
                'unit_amount': 4,
                'employee_id': archived_employee.id,
            })

    def test_cannot_convert_task_with_timesheets_in_private_task(self):
        self.env['account.analytic.line'].create({
            'name': '/',
            'unit_amount': 1,
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'employee_id': self.empl_employee.id,
        })
        with self.assertRaises(UserError):
            self.task1.project_id = False

        self.task1.parent_id = self.task2
        self.task1.project_id = self.project_customer

        with self.assertRaises(UserError):
            self.task1.project_id = False


