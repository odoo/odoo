# -*- coding: utf-8 -*-
import psycopg2

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestAnalyticPlanOperations(TransactionCase):
    def test_delete_plan(self):
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan'})
        column = plan._column_name()

        # columns exists
        self.env.cr.execute(f"SELECT {column} FROM account_analytic_line LIMIT 1")

        plan.unlink()
        with self.assertRaises(psycopg2.errors.UndefinedColumn), mute_logger('odoo.sql_db'):
            # column has been deleted
            self.env.cr.execute(f"SELECT {column} FROM account_analytic_line LIMIT 1")

    def test_delete_subplan(self):
        parent = self.env['account.analytic.plan'].create({'name': 'Parent Plan'})
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan', 'parent_id': parent.id})
        other_plan = self.env['account.analytic.plan'].create({'name': 'Other Plan', 'parent_id': parent.id})
        self.assertFalse(plan._find_plan_column('account.analytic.line'))
        related_field = plan._find_related_field('account.analytic.line')
        self.assertTrue(related_field.exists())
        other_plan.unlink()
        self.assertTrue(related_field.exists())
        plan.unlink()
        self.assertFalse(related_field.exists())

    def test_rename_plan(self):
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan'})
        column = plan._find_plan_column('account.analytic.line')
        plan.name = 'New name'
        self.assertEqual(column.field_description, 'New name')

    def test_plan_column_label_follows_plan_translations(self):
        self.env['res.lang']._activate_lang('fr_FR')
        plan = self.env['account.analytic.plan'].create({'name': 'Departments'})
        subplan = self.env['account.analytic.plan'].create({'name': 'Teams', 'parent_id': plan.id})
        column = plan._find_plan_column('account.analytic.line')
        related_field = subplan._find_related_field('account.analytic.line')
        line_fr = self.env['account.analytic.line'].with_context(lang='fr_FR')

        plan.update_field_translations('name', {'fr_FR': 'Services'})
        self.assertEqual(column.with_context(lang='fr_FR').field_description, 'Services')
        self.assertEqual(column.with_context(lang='en_US').field_description, 'Departments')
        self.assertEqual(related_field.with_context(lang='fr_FR').field_description, 'Services (1)')
        label_fr = line_fr.fields_get([related_field.name], ['string'])[related_field.name]['string']
        self.assertEqual(label_fr, 'Services (1)')

        plan.with_context(lang='fr_FR').name = 'Divisions'
        self.assertEqual(column.with_context(lang='fr_FR').field_description, 'Divisions')
        self.assertEqual(column.with_context(lang='en_US').field_description, 'Departments')

        plan.name = 'Units'
        self.assertEqual(column.with_context(lang='en_US').field_description, 'Units')
        self.assertEqual(column.with_context(lang='fr_FR').field_description, 'Divisions')
        self.assertEqual(related_field.with_context(lang='en_US').field_description, 'Units (1)')

    def test_plan_column_label_translated_without_plan_access(self):
        self.env['res.lang']._activate_lang('fr_FR')
        plan = self.env['account.analytic.plan'].create({'name': 'Departments'})
        subplan = self.env['account.analytic.plan'].create({'name': 'Teams', 'parent_id': plan.id})
        plan.update_field_translations('name', {'fr_FR': 'Services'})
        column_name = plan._strict_column_name()
        related_name = subplan._hierarchy_name()[1]
        user = new_test_user(self.env, login='employee_no_plan_access', groups='base.group_user')
        self.assertFalse(self.env['account.analytic.plan'].with_user(user).has_access('read'))

        labels = self.env['account.analytic.line'].with_user(user).with_context(lang='fr_FR').fields_get(
            [column_name, related_name], ['string'],
        )
        self.assertEqual(labels[column_name]['string'], 'Services')
        self.assertEqual(labels[related_name]['string'], 'Services (1)')

    def test_project_plan_column_keeps_declared_label(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['ir.module.module'].search([('name', '=', 'analytic')])._update_translations('fr_FR')
        field = self.env['ir.model.fields']._get('account.analytic.line', 'account_id')
        declared_label = self.env['account.analytic.line']._fields['account_id'].string
        label_fr = field.with_context(lang='fr_FR').field_description
        project_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
        self.assertNotEqual(label_fr, declared_label)
        self.assertNotEqual(label_fr, project_plan.with_context(lang='fr_FR').name)

        project_plan.name = 'Projects and Contracts'
        project_plan.with_context(lang='fr_FR').name = 'Projets et contrats'
        self.env['account.analytic.plan'].create({'name': 'Departments'})
        self.env.flush_all()
        self.env['ir.model.fields']._reflect_fields(['account.analytic.line'])
        self.env.invalidate_all()

        self.assertEqual(field.with_context(lang='en_US').field_description, declared_label)
        self.assertEqual(field.with_context(lang='fr_FR').field_description, label_fr)

    def test_plan_column_label_after_language_install(self):
        plan = self.env.ref('analytic.analytic_plan_departments', raise_if_not_found=False)
        if not plan:
            plan = self.env['account.analytic.plan'].create({'name': 'Departments'})
            self.env['ir.model.data'].create({
                'module': 'analytic',
                'name': 'analytic_plan_departments',
                'model': plan._name,
                'res_id': plan.id,
            })
        column = plan._find_plan_column('account.analytic.line')

        self.env['res.lang']._activate_lang('fr_FR')
        self.env['ir.module.module'].search([('name', '=', 'analytic')])._update_translations('fr_FR')

        plan_name_fr = plan.with_context(lang='fr_FR').name
        self.assertNotEqual(plan_name_fr, plan.with_context(lang='en_US').name)
        self.assertEqual(column.with_context(lang='fr_FR').field_description, plan_name_fr)
        self.assertEqual(column.with_context(lang='en_US').field_description, plan.with_context(lang='en_US').name)

    def test_promote_subplan(self):
        parent = self.env['account.analytic.plan'].create({'name': 'Parent Plan'})
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan', 'parent_id': parent.id})
        self.assertFalse(plan._find_plan_column('account.analytic.line'))
        plan_field = plan._find_related_field('account.analytic.line')
        self.assertTrue(plan_field)
        plan.parent_id = False
        self.assertTrue(plan._find_plan_column('account.analytic.line'))
        self.assertFalse(plan._find_related_field('account.analytic.line'))
        self.assertFalse(plan_field.exists())

    def test_demote_plan(self):
        parent = self.env['account.analytic.plan'].create({'name': 'Parent Plan'})
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan'})
        self.assertTrue(plan._find_plan_column('account.analytic.line'))
        self.assertFalse(plan._find_related_field('account.analytic.line'))
        plan.parent_id = parent
        self.assertFalse(plan._find_plan_column('account.analytic.line'))
        self.assertTrue(plan._find_related_field('account.analytic.line'))

    def test_delete_plan_with_view(self):
        plan = self.env['account.analytic.plan'].create({'name': 'Test Plan'})
        column = plan._column_name()

        self.env['ir.ui.view'].create({
            'name': 'Manual view',
            'model': 'account.analytic.line',
            'type': 'search',
            'arch': f'<search><field name="{column}"/></search>',
        })

        # can't delete a plan still used in a view
        with self.assertRaisesRegex(UserError, 'still present in views'):
            plan.unlink()

    def test_validate_deleted_account(self):
        plan, mandatory_plan = self.env['account.analytic.plan'].create([{
            'name': 'Test Plan',
        }, {
            'name': 'Mandatory Plan',
            'default_applicability': 'mandatory',
        }])
        test_account, mandatory_account = self.env['account.analytic.account'].create([{
            'name': 'Test Account',
            'code': 'TAC',
            'plan_id': plan.id,
        }, {
            'name': 'Mandatory Account',
            'code': 'manda',
            'plan_id': mandatory_plan.id,
        }])
        distribution_model = self.env['account.analytic.distribution.model'].create({}).with_context(validate_analytic=True)

        # the configuration makes it raise an error
        distribution_model.analytic_distribution = {f"{test_account.id}": 100}
        with self.assertRaisesRegex(UserError, r'require a 100% analytic distribution'):
            distribution_model._validate_distribution()

        # once it is fixed, the error is not raised anymore
        distribution_model.analytic_distribution = {f"{test_account.id},{mandatory_account.id}": 100}
        distribution_model._validate_distribution()

        # even by keeping a deleted account, the validation still works
        test_account.unlink()
        plan.unlink()
        distribution_model._validate_distribution()

    def test_validate_company_plans(self):
        company_2 = self.env['res.company'].create({
            'name': 'company_2',
        })
        plan = self.env['account.analytic.plan'].create([{
            'name': 'Plan',
            'default_applicability': 'optional',
        }])
        applicability = self.env['account.analytic.applicability'].create({
            'business_domain': 'general',
            'analytic_plan_id': plan.id,
            'applicability': 'mandatory',
            'company_id': company_2.id,
        })
        self.env['account.analytic.account'].create([{
            'name': 'Mandatory Account',
            'code': 'manda',
            'plan_id': plan.id,
        }])
        distribution_model = self.env['account.analytic.distribution.model'].create({}).with_context(validate_analytic=True)

        # mandatory applicability is only in company_2, should not raise for company_1
        distribution_model._validate_distribution(business_domain='general', company_id=self.env.company.id)

        applicability.company_id = False
        # It should apply for all companies now
        with self.assertRaisesRegex(UserError, r'require a 100% analytic distribution'):
            distribution_model._validate_distribution(business_domain='general', company_id=self.env.company.id)
        with self.assertRaisesRegex(UserError, r'require a 100% analytic distribution'):
            distribution_model._validate_distribution(business_domain='general')
