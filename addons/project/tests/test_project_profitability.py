# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, users, tagged
from odoo.addons.mail.tests.common import mail_new_test_user


class TestProjectProfitabilityCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.partner = cls.env['res.partner'].create({
            'name': 'Georges',
            'email': 'georges@project-profitability.com'})

        cls.analytic_plan = cls.env['account.analytic.plan'].create({
            'name': 'Plan A',
        })
        cls.analytic_account = cls.env['account.analytic.account'].create({
            'name': 'Project - AA',
            'code': 'AA-1234',
            'plan_id': cls.analytic_plan.id,
        })
        cls.project = cls.env['project.project'].with_context({'mail_create_nolog': True}).create({
            'name': 'Project',
            'partner_id': cls.partner.id,
            'account_id': cls.analytic_account.id,
        })
        cls.task = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Task',
            'project_id': cls.project.id,
        })
        cls.project_profitability_items_empty = {
            'revenues': {'data': [], 'total': {'invoiced': 0.0, 'to_invoice': 0.0}},
            'costs': {'data': [], 'total': {'billed': 0.0, 'to_bill': 0.0}},
        }
        cls.foreign_currency = cls.env['res.currency'].create({
            'name': 'Chaos orb',
            'symbol': '☺',
            'rounding': 0.001,
            'position': 'after',
            'currency_unit_label': 'Chaos',
            'currency_subunit_label': 'orb',
        })
        cls.env['res.currency.rate'].create({
            'name': '2016-01-01',
            'rate': '5.0',
            'currency_id': cls.foreign_currency.id,
        })

class TestProfitability(TestProjectProfitabilityCommon):
    def test_project_profitability(self):
        """ Test the project profitability has no data found

            In this module, the project profitability should have no data.
            So the no revenue and cost should be found.
        """
        self.assertDictEqual(
            self.project._get_profitability_items(False),
            self.project_profitability_items_empty,
            'The profitability data of the project should be return no data and so 0 for each total amount.'
        )

    def test_change_analytic_account_plan(self):
        """ Changing the plan of an analytic account moves it to the right plan field on the projects,
            unless the project already has an account for the new plan.
            The user doesn't need any access right on the projects. """
        project_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
        plan_fname = self.analytic_plan._column_name()
        self.analytic_account.plan_id = project_plan
        self.project.privacy_visibility = 'followers'
        accountant = mail_new_test_user(self.env, 'accountant', groups='base.group_user,analytic.group_analytic_accounting')
        self.assertFalse(self.project.with_user(accountant).has_access('write'))

        account = self.analytic_account.with_user(accountant)
        self.assertFalse(account.get_plan_change_warning(project_plan.id), "There is nothing to confirm if the plan doesn't change.")
        self.assertIn("the following project(s): Project.", account.get_plan_change_warning(self.analytic_plan.id))
        account.plan_id = self.analytic_plan
        self.assertRecordValues(self.project, [{'account_id': False, plan_fname: account.id}])

        self.project._create_analytic_account()
        other_account = self.project.account_id.with_user(accountant)
        self.assertIn(
            "also be removed from the project(s) that already have an account in the 'Plan A' plan: Project.",
            other_account.get_plan_change_warning(self.analytic_plan.id),
        )
        other_account.plan_id = self.analytic_plan
        self.assertRecordValues(self.project, [{'account_id': False, plan_fname: account.id}])

    def test_analytic_account_projects_stat_button(self):
        """ The projects stat button includes the projects using the account in any plan. """
        self.project.write({'account_id': False, self.analytic_plan._column_name(): self.analytic_account.id})
        self.assertEqual(self.analytic_account.project_count, 1)
        self.assertEqual(self.analytic_account.action_view_projects()['res_id'], self.project.id)

        other_project = self.project.copy()
        other_project._create_analytic_account()
        projects = self.project + other_project
        self.analytic_account.invalidate_recordset(['project_count'])
        self.assertEqual(self.analytic_account.project_count, 2)
        self.assertEqual(other_project.account_id.project_count, 1)
        action = self.analytic_account.action_view_projects()
        self.assertNotIn('res_id', action)
        self.assertEqual(self.env['project.project'].search(action['domain']), projects)


@tagged('-at_install', 'post_install')
class TestProjectProfitabilityAccess(TestProjectProfitabilityCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.project_user = mail_new_test_user(cls.env, 'Project User', groups='project.group_project_user')
        cls.project_manager = mail_new_test_user(cls.env, 'Project Admin', groups='project.group_project_manager')

    @users('Project User', 'Project Admin')
    def test_project_profitability_read(self):
        """ Test the project profitability read access rights

            In other modules, project profitability may contain some data.
            The project user and project admin should have read access rights to project profitability.
        """
        self.project.with_user(self.env.user)._get_profitability_items(False)
