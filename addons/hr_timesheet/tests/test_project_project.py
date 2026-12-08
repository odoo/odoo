# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProjectProject(TransactionCase):

    def test_create_projects(self):
        """
            Test creating some projects and check analytic account generated

            Test case:
            =========
            - Create 4 projects and 2 of them should have timesheets feature enabled
            - Check the projects with timesheets enabled have an analytic account generated
        """
        analytic_accounting_group_id = self.env.ref('analytic.group_analytic_accounting').id
        self.env.user.group_ids = [Command.unlink(analytic_accounting_group_id)]
        self.env.ref('base.group_user').implied_ids = [Command.unlink(analytic_accounting_group_id)]
        self.assertFalse(self.env.user.has_group('analytic.group_analytic_accounting'), "The Analytic Accounting option must be disabled.")
        project1, project2, project3, project4 = self.env['project.project'].create([{
            'name': 'Project 1 (no timesheets)',
            'allow_timesheets': False,
        }, {
            'name': 'Project 2 (timesheets)',
            'allow_timesheets': True,
        }, {
            'name': 'Project 3 (no timesheets)',
            'allow_timesheets': False,
        }, {
            'name': 'Project 4 (timesheets)',
            'allow_timesheets': True,
        }])

        self.assertFalse(project1.account_id, 'Project 1 should not have an analytic account')
        self.assertTrue(project2.account_id, 'Project 2 should have an analytic account')
        self.assertEqual(
            project2.name,
            project2.account_id.name,
            'Project 2 should have the same name as its analytic account'
        )
        self.assertFalse(project3.account_id, 'Project 3 should not have an analytic account')
        self.assertTrue(project4.account_id, 'Project 4 should have an analytic account')
        self.assertEqual(
            project4.name,
            project4.account_id.name,
            'Project 4 should have the same name as its analytic account'
        )

    def test_create_projects_with_default_analytic_account(self):
        project_plan_id = self.env['ir.config_parameter'].sudo().get_int('analytic.analytic_plan_projects')
        if not project_plan_id:
            project_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
            project_plan_id = project_plan.id
        analytic_account = self.env['account.analytic.account'].create({'name': 'Test Analytic Account', 'plan_id': project_plan_id})
        project1, project2 = self.env['project.project'].with_context(default_account_id=analytic_account.id).create([{
            'name': 'Project 1 (no timesheets)',
            'allow_timesheets': False,
            'account_id': analytic_account.id,
        }, {
            'name': 'Project 2 (timesheets)',
            'allow_timesheets': True,
            'account_id': analytic_account.id,
        }])
        self.assertEqual(project1.account_id, analytic_account, 'Project 1 should have the default analytic account')
        self.assertEqual(project2.account_id, analytic_account, 'Project 2 should have the default analytic account')

    def test_create_analytic_account_without_timesheets_with_analytic_accounting(self):
        """ With the analytic accounting option enabled, creating a project
        with timesheets disabled creates an analytic account.
        """
        self.env.user.group_ids = [Command.link(self.env.ref('analytic.group_analytic_accounting').id)]
        project = self.env['project.project'].create({
            'name': 'Project without timesheets',
            'allow_timesheets': False,
        })
        self.assertTrue(project.account_id, "An analytic account should be created with the analytic accounting option, even without timesheets.")
        self.assertEqual(project.account_id.name, project.name)

    def test_create_analytic_account_with_default_timesheets(self):
        """ With the analytic accounting option disabled, creating a project
        without specifying the timesheets setting uses its default value
        (enabled), so an analytic account is created.
        """
        analytic_accounting_group_id = self.env.ref('analytic.group_analytic_accounting').id
        self.env.user.group_ids = [Command.unlink(analytic_accounting_group_id)]
        self.env.ref('base.group_user').implied_ids = [Command.unlink(analytic_accounting_group_id)]
        self.assertFalse(self.env.user.has_group('analytic.group_analytic_accounting'), "The Analytic Accounting option must be disabled.")
        project = self.env['project.project'].create({
            'name': 'Project with default timesheets setting',
        })
        self.assertTrue(project.allow_timesheets, "Timesheets should be enabled by default.")
        self.assertTrue(project.account_id, "An analytic account should be created for a project using timesheets by default.")

    def test_compute_total_timesheet_time(self):
        employee = self.env['hr.employee'].create({
             'name': 'Test Employee',
        })

        project = self.env['project.project'].create({
            'name': 'Test Project',
            'allocated_hours': 1.0,
        })

        self.env['project.task'].create({
            'name': 'Test Task',
            'project_id': project.id,
            'timesheet_ids': [
                Command.create({
                    'name': '/',
                    'employee_id': employee.id,
                    'unit_amount': 0.5,
                }),
                Command.create({
                    'name': '/',
                    'employee_id': employee.id,
                    'unit_amount': 0.25,
                }),
            ],
        })

        self.assertEqual(project.total_timesheet_time, 0.75, 'The total timesheet time should be 0.75 (00:45) hours.')
