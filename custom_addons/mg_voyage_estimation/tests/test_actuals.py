"""Actual result drills through native posted GL/analytic entries and permissions."""
from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import EstimateFixture


@tagged('post_install', '-at_install')
class TestVoyageEstimateActuals(EstimateFixture, AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.actual_plan = cls.env['account.analytic.plan'].create({'name': 'SP04 voyage actual dimension'})
        cls.actual_account = cls.env['account.analytic.account'].create({
            'name': 'SP04 estimate accounting scope', 'plan_id': cls.actual_plan.id,
            'company_id': cls.company.id})
        cls.other_actual_account = cls.env['account.analytic.account'].create({
            'name': 'SP04 other accounting scope', 'plan_id': cls.actual_plan.id,
            'company_id': cls.company.id})
        cls.accountant = new_test_user(cls.env, login='sp04_actual_accountant',
            groups='mg_chartering.group_chartering_user,sales_team.group_sale_salesman_all_leads,'
                   'account.group_account_readonly,analytic.group_analytic_accounting',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])

    def _entry(self, account=None, revenue=200, cost=60, distribution=100):
        account = account or self.actual_account
        return self.env['account.move'].create({
            'date': fields.Date.today(), 'journal_id': self.company_data['default_journal_misc'].id,
            'line_ids': [
                Command.create({'name': 'SP04 actual freight',
                    'account_id': self.company_data['default_account_revenue'].id,
                    'credit': revenue, 'analytic_distribution': {str(account.id): distribution}}),
                Command.create({'name': 'SP04 actual service',
                    'account_id': self.company_data['default_account_expense'].id,
                    'debit': cost, 'analytic_distribution': {str(account.id): distribution}}),
                Command.create({'name': 'SP04 balance sheet counterpart',
                    'account_id': self.company_data['default_account_receivable'].id,
                    'partner_id': self.partner.id, 'debit': revenue - cost,
                    'analytic_distribution': {str(account.id): distribution}}),
            ],
        })

    def _actual_estimate(self, **overrides):
        return self._estimate(analytic_account_id=self.actual_account.id, **overrides)

    def _read_actuals(self, estimate, user=None):
        # Financial postings can change after the form was read in this request;
        # opening/refreshing the form reads a fresh nonstored result.
        estimate.invalidate_recordset(['actual_state', 'actual_revenue', 'actual_cost',
            'actual_result', 'actual_line_count'])
        return self._as(estimate, user or self.accountant)

    def test_not_configured_and_restricted_are_distinct_from_zero_results(self):
        estimate = self._estimate()
        self.assertEqual(self._as(estimate).actual_state, 'not_configured')
        estimate.write({'analytic_account_id': self.actual_account.id})
        maker_result = self._read_actuals(estimate, self.maker)
        self.assertEqual(maker_result.actual_state, 'restricted')
        self.assertEqual(maker_result.actual_line_count, 0)
        with self.assertRaises(AccessError):
            maker_result.action_actual_lines()
        self.assertEqual(self._read_actuals(estimate).actual_state, 'no_data')

    def test_result_uses_posted_gl_and_native_allocations_once(self):
        estimate = self._actual_estimate()
        posted = self._entry(distribution=50)
        posted.action_post()
        draft = self._entry(revenue=9000, cost=8000)
        unrelated = self._entry(account=self.other_actual_account, revenue=7000, cost=6000)
        unrelated.action_post()
        manual = self.env['account.analytic.line'].with_context(analytic_plan_id=self.actual_plan.id).create({
            'name': 'SP04 non-GL operational analytic item', 'auto_account_id': self.actual_account.id,
            'company_id': self.company.id, 'amount': -999})
        result = self._read_actuals(estimate)
        self.assertEqual(result.actual_state, 'available')
        self.assertEqual(result.actual_revenue, 100)
        self.assertEqual(result.actual_cost, 30)
        self.assertEqual(result.actual_result, 70)
        self.assertEqual(result.actual_line_count, 2)
        self.assertEqual(result.actual_currency_id, self.company.currency_id)
        self.assertEqual(result.operating_result, 30000)
        action = result.action_actual_lines()
        lines = self._as(self.env['account.analytic.line'], self.accountant).search(action['domain'])
        self.assertEqual(lines.move_line_id.move_id, posted)
        self.assertNotIn(draft, lines.move_line_id.move_id)
        self.assertNotIn(unrelated, lines.move_line_id.move_id)
        self.assertNotIn(manual, lines)
        self.assertEqual(action['views'], [(False, 'list'), (False, 'form')])

    def test_actual_scope_works_in_non_project_analytic_plan(self):
        estimate = self._actual_estimate()
        project_plan, _other_plans = self.env['account.analytic.plan']._get_all_plans()
        self.assertNotEqual(self.actual_plan, project_plan)
        move = self._entry()
        move.action_post()
        result = self._read_actuals(estimate)
        self.assertEqual(result.actual_result, 140)
        self.assertEqual(result.actual_line_count, 2)

    def test_native_reversal_offsets_recognized_revenue_and_cost(self):
        estimate = self._actual_estimate()
        posted = self._entry()
        posted.action_post()
        reversal = posted._reverse_moves([{'date': fields.Date.today()}])
        reversal.action_post()
        result = self._read_actuals(estimate)
        self.assertEqual(result.actual_state, 'available')
        self.assertEqual(result.actual_revenue, 0)
        self.assertEqual(result.actual_cost, 0)
        self.assertEqual(result.actual_result, 0)
        self.assertEqual(result.actual_line_count, 4)

    def test_actual_financial_fields_cannot_be_forged_in_api_or_defaults(self):
        estimate = self._actual_estimate()
        for field_name, value in (('actual_revenue', 100000), ('actual_cost', 0),
                                 ('actual_result', 100000), ('actual_line_count', 99),
                                 ('actual_state', 'available'),
                                 ('actual_currency_id', self.company.currency_id.id)):
            with self.subTest(field=field_name), self.assertRaises(AccessError):
                estimate.write({field_name: value})
        values = {'name': 'SP04 defaults are not actual postings',
            'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
            'fixture_id': estimate.fixture_id.id, 'vessel_id': self.vessel.id,
            'analytic_account_id': self.actual_account.id}
        with self.assertRaises(AccessError):
            self._as(self.env['mg.voyage.estimate']).create(dict(values, actual_result=999))
        created = self._as(self.env['mg.voyage.estimate']).with_context(
            default_actual_result=999, default_actual_state='available').create(values)
        self.assertNotEqual(created.actual_state, 'available')
        self.assertEqual(created.actual_result, 0)

    def test_journal_item_rules_filter_even_when_analytic_items_are_readable(self):
        estimate = self._actual_estimate()
        posted = self._entry()
        posted.action_post()
        self.env['ir.rule'].create({
            'name': 'SP04 deny actual journal item metadata',
            'model_id': self.env['ir.model']._get_id('account.move.line'),
            'domain_force': "[('id', '=', 0)]",
        })
        result = self._read_actuals(estimate)
        self.assertEqual(result.actual_state, 'no_data')
        self.assertEqual(result.actual_result, 0)
        self.assertEqual(result.actual_line_count, 0)
        self.assertFalse(self._as(self.env['account.analytic.line'], self.accountant).search(
            result.action_actual_lines()['domain']))

    def test_restricted_vessel_cannot_use_accounting_drilldown(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        estimate = self._actual_estimate(fixture=fixture)
        move = self._entry()
        move.action_post()
        self.scoped.write({'group_ids': [
            Command.link(self.env.ref('account.group_account_readonly').id),
            Command.link(self.env.ref('analytic.group_analytic_accounting').id)]})
        with self.assertRaises(AccessError):
            self._as(estimate, self.scoped).action_actual_lines()
        with self.assertRaises(AccessError):
            self._as(estimate, self.scoped).read(['actual_result'])

    def test_actual_postings_do_not_rewrite_estimate_approval_snapshot(self):
        estimate = self._approve_estimate(self._actual_estimate())
        snapshot = estimate.approval_snapshot_hash
        move = self._entry()
        move.action_post()
        self.assertEqual(self._read_actuals(estimate).actual_result, 140)
        self.assertEqual(estimate.approval_snapshot_hash, snapshot)
        self.assertTrue(estimate.approval_valid)
        self.assertEqual(estimate.operating_result, 30000)

    def test_actual_currency_is_company_currency_separate_from_commercial_study(self):
        commercial_currency = self.env['res.currency'].create({
            'name': 'AC4', 'symbol': 'AC4', 'rounding': .01, 'active': True})
        estimate = self._actual_estimate(populate=False, currency_id=commercial_currency.id)
        move = self._entry()
        move.action_post()
        result = self._read_actuals(estimate)
        self.assertEqual(result.currency_id, commercial_currency)
        self.assertEqual(result.actual_currency_id, self.company.currency_id)
        self.assertNotEqual(result.actual_currency_id, result.currency_id)
        self.assertEqual(result.actual_result, 140)
