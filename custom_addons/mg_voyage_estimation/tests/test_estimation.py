"""Commercial calculation, version evidence and access tests on real Odoo models."""
from datetime import timedelta
from math import isfinite

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import EstimateFixture


@tagged('post_install', '-at_install')
class TestVoyageEstimation(EstimateFixture, AccountTestInvoicingCommon):
    def test_baseline_days_fuel_commercial_results(self):
        estimate = self._estimate()
        expected = {
            'laden_sea_days': 1, 'ballast_sea_days': .5, 'sea_days': 1.5,
            'port_days': 3.5, 'total_days': 5, 'distance_nm': 360,
            'voyage_revenue': 51000, 'bunker_cost': 12000,
            'voyage_expenses': 16000, 'operating_expenses': 5000,
            'total_expenses': 21000, 'voyage_contribution': 35000,
            'operating_result': 30000, 'tce': 7000,
            'cost_per_tonne': 21, 'cost_per_nm': self.company.currency_id.round(21000 / 360),
            'break_even_freight_rate': 20, 'profitability_margin': 30000 / 51000 * 100,
        }
        for field_name, value in expected.items():
            with self.subTest(field=field_name):
                self.assertAlmostEqual(estimate[field_name], value, places=5)
        self.assertAlmostEqual(estimate.fuel_ids.quantity, 24)
        self.assertAlmostEqual(estimate.fuel_ids.amount, 12000)
        self.assertEqual(estimate.amount, 21000, 'Approval authority is evaluated over total estimated cost.')

    def test_tce_uses_selected_policy_and_is_separate_from_result(self):
        estimate = self._estimate()
        self.assertTrue(estimate.can_compute_tce)
        self.assertEqual(estimate.tce, 7000)
        self.assertNotEqual(estimate.tce, estimate.operating_result)
        self._as(self.tce_policy, self.manager).write({
            'denominator': 'sea_days', 'include_bunker': False,
            'cost_category_ids': [Command.set(self.port_category.ids)],
        })
        estimate.invalidate_recordset()
        self.assertAlmostEqual(estimate.tce, (51000 - 3000) / 1.5)
        self.assertEqual(estimate.operating_result, 30000)

    def test_quantity_bases_use_operational_values(self):
        estimate = self._estimate(populate=False)
        line = self._as(self.env['mg.voyage.estimate.line']).create({
            'estimate_id': estimate.id, 'line_type': 'revenue', 'revenue_kind': 'other',
            'description': 'Distance based service', 'quantity_basis': 'nautical_miles',
            'quantity': 2, 'unit_price': 3, 'currency_id': estimate.currency_id.id,
        })
        self.assertEqual(line.effective_quantity, 720)
        self.assertEqual(line.amount, 2160)
        estimate.write({'ballast_distance_nm': 240})
        self.assertEqual(line.effective_quantity, 960)
        self.assertEqual(line.amount, 2880)

    def test_estimate_has_independent_approval_cost_snapshot(self):
        estimate = self._estimate()
        self._approve_estimate(estimate)
        self.assertEqual(estimate.amount, 21000)
        self.assertEqual(estimate.approval_request_id.status, 'approved')
        self.assertTrue(estimate.approval_snapshot_hash)
        self.assertEqual(estimate.fixture_id.sale_order_id.state, 'draft')

    def test_pending_header_change_invalidates_previous_request(self):
        estimate = self._estimate()
        estimate.action_submit()
        request = estimate.approval_request_id
        snapshot = request.snapshot_hash
        with self.assertRaises(UserError):
            estimate.write({'loading_days': 3})
        estimate.action_revise_draft()
        estimate.write({'loading_days': 3})
        self.assertFalse(estimate.approval_valid)
        self.assertNotEqual(request.status, 'pending')
        self.assertEqual(request.snapshot_hash, snapshot)
        with self.assertRaises(UserError):
            self._as(estimate, self.approver).action_approve()

    def test_pending_line_change_invalidates_previous_request(self):
        estimate = self._estimate()
        estimate.action_submit()
        request = estimate.approval_request_id
        with self.assertRaises(UserError):
            estimate.line_ids.filtered(lambda line: line.revenue_kind == 'freight').write({'unit_price': 51})
        estimate.action_revise_draft()
        estimate.line_ids.filtered(lambda line: line.revenue_kind == 'freight').write({'unit_price': 51})
        self.assertNotEqual(request.status, 'pending')
        self.assertFalse(estimate.approval_valid)
        self.assertEqual(estimate.voyage_revenue, 52000)

    def test_pending_bunker_change_invalidates_previous_request(self):
        estimate = self._estimate()
        estimate.action_submit()
        request = estimate.approval_request_id
        with self.assertRaises(UserError):
            estimate.fuel_ids.write({'unit_price': 550})
        estimate.action_revise_draft()
        estimate.fuel_ids.write({'unit_price': 550})
        self.assertNotEqual(request.status, 'pending')
        self.assertEqual(estimate.bunker_cost, 13200)

    def test_pending_child_unlink_invalidates_previous_request(self):
        estimate = self._estimate()
        estimate.action_submit()
        request = estimate.approval_request_id
        with self.assertRaises(UserError):
            estimate.line_ids.filtered(lambda line: line.revenue_kind == 'other').unlink()
        estimate.action_revise_draft()
        estimate.line_ids.filtered(lambda line: line.revenue_kind == 'other').unlink()
        self.assertNotEqual(request.status, 'pending')
        self.assertEqual(estimate.voyage_revenue, 50000)

    def test_approved_original_headers_and_children_remain_immutable(self):
        estimate = self._approve_estimate(self._estimate())
        request = estimate.approval_request_id
        for record, values in (
            (estimate, {'cargo_tonnes': 999}),
            (estimate, {'estimate_date': fields.Date.today() + timedelta(days=1)}),
            (estimate.line_ids[:1], {'unit_price': 100}),
            (estimate.fuel_ids, {'port_tpd': 3}),
        ):
            with self.subTest(model=record._name, values=values), self.assertRaises(UserError):
                record.write(values)
        with self.assertRaises(UserError):
            estimate.line_ids[:1].unlink()
        with self.assertRaises(UserError):
            self._as(self.env['mg.voyage.estimate.bunker']).create({
                'estimate_id': estimate.id, 'product_id': self.bunker_product.id,
                'sea_laden_tpd': 1, 'unit_price': 1,
            })
        with self.assertRaises(UserError):
            estimate.action_reset_approval()
        self.assertEqual(estimate.approval_request_id, request)
        self.assertEqual(estimate.operating_result, 30000)

    def test_state_approval_and_derived_cost_cannot_be_forged(self):
        estimate = self._estimate()
        for values in ({'state': 'approved'}, {'approval_valid': True},
                       {'amount': 1}, {'revision_number': 8}, {'estimate_kind': 'forecast'}):
            with self.subTest(values=values), self.assertRaises(UserError):
                estimate.with_context(mg_skip_approval=True, mg_estimate_internal=True).write(values)
        self.assertEqual(estimate.state, 'draft')
        self.assertEqual(estimate.amount, 21000)

    def test_untrusted_context_cannot_initialize_approved_revision(self):
        source = self._estimate()
        estimate = self._as(self.env['mg.voyage.estimate']).with_context(
            default_state='approved', default_approval_valid=True,
            default_estimate_kind='forecast', default_revision_number=99,
            default_original_id=source.id, mg_estimate_internal=True).create({
                'fixture_id': source.fixture_id.id, 'vessel_id': self.vessel.id,
                'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
                'estimate_date': fields.Date.today(), 'tce_policy_id': self.tce_policy.id,
            })
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_valid)
        self.assertEqual(estimate.estimate_kind, 'original')
        self.assertNotEqual(estimate.original_id, source)
        self.assertNotEqual(estimate.revision_number, 99)

    def test_forecast_preserves_approved_original_and_history(self):
        original = self._approve_estimate(self._estimate())
        original_request = original.approval_request_id
        forecast = self._revision(original)
        self.assertNotEqual(forecast, original)
        self.assertEqual(forecast.estimate_kind, 'forecast')
        self.assertEqual(forecast.original_id, original)
        self.assertEqual(forecast.previous_estimate_id, original)
        self.assertGreater(forecast.revision_number, original.revision_number)
        self.assertEqual(forecast.state, 'draft')
        self.assertFalse(forecast.approval_valid)
        forecast.fuel_ids.write({'unit_price': 600})
        self.assertEqual(forecast.bunker_cost, 14400)
        self.assertEqual(original.bunker_cost, 12000)
        self.assertEqual(original.approval_request_id, original_request)
        self.assertEqual(original_request.status, 'approved')

    def test_forecast_requires_an_approved_original(self):
        draft = self._estimate()
        with self.assertRaises(UserError):
            self._revision(draft)
        draft.action_submit()
        with self.assertRaises(UserError):
            self._revision(draft)

    def test_scenario_from_draft_does_not_mutate_source(self):
        original = self._estimate()
        scenario = self._revision(original, kind='scenario', fuel_price_factor=1.1)
        self.assertEqual(scenario.estimate_kind, 'scenario')
        self.assertEqual(scenario.bunker_cost, 13200)
        self.assertEqual(original.bunker_cost, 12000)
        self.assertEqual(original.state, 'draft')
        self.assertFalse(scenario.approval_request_id)

    def test_sensitivity_factors_recalculate_each_economic_basis(self):
        original = self._approve_estimate(self._estimate())
        scenario = self._revision(original, kind='scenario', fuel_price_factor=1.1,
            duration_factor=1.2, cargo_factor=.9, freight_factor=1.05)
        expected = {
            'total_days': 6, 'cargo_tonnes': 900, 'bunker_cost': 15840,
            'voyage_revenue': 48250, 'voyage_expenses': 19840,
            'operating_expenses': 6000, 'total_expenses': 25840,
            'operating_result': 22410, 'tce': 4735,
        }
        for field_name, value in expected.items():
            with self.subTest(field=field_name):
                self.assertAlmostEqual(scenario[field_name], value, places=5)
        self.assertAlmostEqual(scenario.fuel_ids.quantity, 28.8)
        self.assertEqual(original.operating_result, 30000)

    def test_distance_factor_affects_steaming_and_fuel_only_as_calculated(self):
        scenario = self._revision(self._estimate(), kind='scenario', distance_factor=2)
        self.assertEqual(scenario.distance_nm, 720)
        self.assertAlmostEqual(scenario.sea_days, 3)
        self.assertAlmostEqual(scenario.port_days, 3.5)
        self.assertAlmostEqual(scenario.fuel_ids.quantity, 41)
        self.assertEqual(scenario.voyage_revenue, 51000)

    def test_forecast_revisions_have_distinct_monotonic_identifiers(self):
        original = self._approve_estimate(self._estimate())
        first, second = self._revision(original), self._revision(original)
        self.assertNotEqual(first.revision_number, second.revision_number)
        self.assertGreater(second.revision_number, first.revision_number)
        self.assertEqual(first.original_id, second.original_id)
        self.assertNotEqual(first.line_ids & second.line_ids, first.line_ids)

    def test_revision_factors_must_be_finite_and_positive(self):
        estimate = self._estimate()
        for factor in ('fuel_price_factor', 'duration_factor', 'distance_factor',
                       'cargo_factor', 'freight_factor'):
            for value in (0, -1, float('nan'), float('inf')):
                with self.subTest(factor=factor, value=value), self.assertRaises(UserError):
                    self._revision(estimate, kind='scenario', **{factor: value})

    def test_zero_denominators_are_explicitly_unavailable(self):
        estimate = self._estimate(populate=False, laden_distance_nm=0, ballast_distance_nm=0,
            loading_days=0, discharging_days=0, waiting_days=0, other_port_days=0, cargo_tonnes=0)
        for flag in ('can_compute_tce', 'can_compute_cost_per_tonne', 'can_compute_cost_per_nm',
                     'can_compute_break_even_freight', 'can_compute_margin'):
            with self.subTest(flag=flag):
                self.assertFalse(estimate[flag])
        for field_name in ('tce', 'cost_per_tonne', 'cost_per_nm',
                           'break_even_freight_rate', 'profitability_margin'):
            self.assertTrue(isfinite(estimate[field_name]))
            self.assertEqual(estimate[field_name], 0)

    def test_operational_and_price_inputs_reject_negative_or_nonfinite_values(self):
        estimate = self._estimate()
        for field_name in ('laden_distance_nm', 'loading_days', 'cargo_tonnes'):
            for value in (-1, float('nan'), float('inf')):
                with self.subTest(field=field_name, value=value), self.assertRaises(UserError):
                    estimate.write({field_name: value})
        for record, field_name in ((estimate.fuel_ids, 'sea_laden_tpd'),
                                   (estimate.fuel_ids, 'unit_price'),
                                   (estimate.line_ids[:1], 'quantity'),
                                   (estimate.line_ids[:1], 'unit_price')):
            with self.subTest(model=record._name, field=field_name), self.assertRaises(UserError):
                record.write({field_name: -1})

    def test_positive_distance_requires_positive_speed(self):
        estimate = self._estimate()
        for field_name in ('laden_speed_knots', 'ballast_speed_knots'):
            with self.subTest(field=field_name), self.assertRaises(UserError):
                estimate.write({field_name: 0})

    def test_cost_lines_require_a_cost_category(self):
        estimate = self._estimate(populate=False)
        with self.assertRaises(UserError):
            self._as(self.env['mg.voyage.estimate.line']).create({
                'estimate_id': estimate.id, 'line_type': 'voyage_cost',
                'description': 'Unclassified cost', 'quantity_basis': 'fixed',
                'quantity': 1, 'unit_price': 1, 'currency_id': estimate.currency_id.id,
            })

    def test_fx_is_captured_at_date_and_approved_history_stays_frozen(self):
        estimate = self._estimate()
        foreign = self.env['res.currency'].create({
            'name': 'SP4', 'symbol': 'SP4', 'rounding': .01, 'active': True,
        })
        self.env['res.currency.rate'].create([
            {'name': estimate.estimate_date, 'currency_id': self.company.currency_id.id,
             'company_id': self.company.id, 'rate': 1},
            {'name': estimate.estimate_date, 'currency_id': foreign.id,
             'company_id': self.company.id, 'rate': 2},
        ])
        line = self._as(self.env['mg.voyage.estimate.line']).create({
            'estimate_id': estimate.id, 'line_type': 'revenue', 'revenue_kind': 'other',
            'description': 'Foreign currency service', 'quantity_basis': 'fixed',
            'quantity': 1, 'unit_price': 100, 'currency_id': foreign.id,
        })
        self.assertAlmostEqual(line.fx_rate, .5)
        self.assertAlmostEqual(line.amount_source, 100)
        self.assertAlmostEqual(line.amount, 50)
        self._approve_estimate(estimate)
        self.env['res.currency.rate'].search([
            ('currency_id', '=', foreign.id), ('company_id', '=', self.company.id),
        ]).write({'rate': 4})
        estimate.invalidate_recordset()
        line.invalidate_recordset()
        self.assertAlmostEqual(line.fx_rate, .5)
        self.assertAlmostEqual(line.amount, 50)
        self.assertAlmostEqual(estimate.voyage_revenue, 51050)

    def test_foreign_currency_without_explicit_rate_fails_closed(self):
        estimate = self._estimate()
        foreign = self.env['res.currency'].create({
            'name': 'SPX', 'symbol': 'SPX', 'rounding': .01, 'active': True,
        })
        with self.assertRaises(UserError):
            self._as(self.env['mg.voyage.estimate.line']).create({
                'estimate_id': estimate.id, 'line_type': 'revenue', 'revenue_kind': 'other',
                'description': 'Missing FX rate', 'quantity_basis': 'fixed',
                'quantity': 1, 'unit_price': 100, 'currency_id': foreign.id,
            })

    def test_conversion_factor_cannot_be_written_by_api_or_context(self):
        line = self._estimate().line_ids[:1]
        with self.assertRaises(UserError):
            line.with_context(mg_estimate_internal=True).write({'fx_rate': 999})
        self.assertEqual(line.fx_rate, 1)

    def test_tce_policy_only_commercial_manager_may_change_formula(self):
        with self.assertRaises(AccessError):
            self._as(self.tce_policy).write({'include_bunker': False})
        self._as(self.tce_policy, self.manager).write({'include_bunker': False})
        self.assertFalse(self.tce_policy.include_bunker)

    def test_used_tce_policy_formula_is_immutable_but_may_be_archived(self):
        estimate = self._approve_estimate(self._estimate())
        for values in ({'include_bunker': False}, {'denominator': 'sea_days'},
                       {'cost_category_ids': [Command.clear()]},
                       {'effective_until': fields.Date.today() - timedelta(days=1)}):
            with self.subTest(values=values), self.assertRaises(UserError):
                self._as(self.tce_policy, self.manager).write(values)
        self._as(self.tce_policy, self.manager).write({'active': False})
        self.assertEqual(estimate.tce, 7000)

    def test_tce_policy_outside_effective_period_cannot_approve(self):
        self._as(self.tce_policy, self.manager).write({
            'effective_from': fields.Date.today() + timedelta(days=1),
        })
        estimate = self._estimate()
        with self.assertRaises(UserError):
            estimate.action_submit()

    def test_cancelled_estimate_is_terminal(self):
        estimate = self._estimate()
        estimate.action_cancel()
        with self.assertRaises(UserError):
            estimate.action_reset_approval()
        with self.assertRaises(UserError):
            estimate.write({'cargo_tonnes': 900})

    def test_estimate_vessel_must_be_covered_by_fixture(self):
        with self.assertRaises(UserError):
            self._estimate(vessel_id=self.vessel_b.id)

    def test_company_cannot_be_rebound_away_from_native_fixture(self):
        estimate = self._estimate()
        with self.assertRaises(UserError):
            estimate.write({'company_id': self.foreign_company.id})

    def test_partial_vessel_access_cannot_reveal_estimate_or_children(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        estimate = self._estimate(fixture=fixture)
        restricted = new_test_user(self.env, login='sp04_estimate_partial_scope',
            groups='mg_chartering.group_chartering_manager,mg_maritime_security.group_vessel_restricted',
            company_id=self.company.id, company_ids=[Command.set(self.company.ids)],
            mg_allowed_vessel_ids=[Command.set(self.vessel.ids)])
        self.vessel_b.write({'active': False})
        for record in (estimate, estimate.line_ids[:1], estimate.fuel_ids):
            with self.subTest(model=record._name), self.assertRaises(AccessError):
                self._as(record, restricted).read(['id'])
        self.assertFalse(self._as(self.env['mg.voyage.estimate'], restricted).search([('id', '=', estimate.id)]))
        self.assertFalse(self._as(self.env['mg.voyage.estimate.line'], restricted).search([
            ('estimate_id', '=', estimate.id)]))

    def test_emergency_submission_cannot_bypass_required_tce_methodology(self):
        self.maker.write({'group_ids': [Command.link(
            self.env.ref('mg_maritime_governance.group_emergency_requester').id)]})
        estimate = self._estimate(tce_policy_id=False)
        estimate.write({'approval_emergency_reason': 'SP04 test requires the same calculation guards'})
        with self.assertRaises(UserError):
            estimate.action_submit_emergency()
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_request_id)
        estimate.write({'tce_policy_id': self.tce_policy.id})
        self._as(self.tce_policy, self.manager).write({'active': False})
        with self.assertRaises(UserError):
            estimate.action_submit_emergency()
        self.assertFalse(estimate.approval_request_id)

    def test_governance_reapproval_cannot_bypass_required_tce_methodology(self):
        self.maker.write({'group_ids': [Command.link(
            self.env.ref('mg_maritime_governance.group_governance_officer').id)]})
        estimate = self._estimate(tce_policy_id=False)
        with self.assertRaises(UserError):
            estimate.action_request_reapproval()
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_request_id)

    def test_revision_and_original_preserve_commercial_scope_after_branching(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        original = self._estimate(fixture=fixture)
        scenario = self._revision(original, kind='scenario')
        other_fixture = self._fixture(agreement=fixture.agreement_id,
            vessels=self.vessel | self.vessel_b)
        for record, values in ((scenario, {'vessel_id': self.vessel_b.id}),
                               (scenario, {'fixture_id': other_fixture.id}),
                               (original, {'vessel_id': self.vessel_b.id}),
                               (original, {'fixture_id': other_fixture.id})):
            with self.subTest(kind=record.estimate_kind, values=values), self.assertRaises(UserError):
                record.write(values)
        self.assertEqual(scenario.vessel_id, original.vessel_id)
        self.assertEqual(scenario.fixture_id, original.fixture_id)

    def test_nonfinite_numeric_defaults_are_rejected_before_assumption_computation(self):
        estimate = self._estimate()
        line_values = {'estimate_id': estimate.id, 'line_type': 'revenue',
            'revenue_kind': 'other', 'description': 'SP04 untrusted numeric default',
            'unit_price': 1, 'currency_id': estimate.currency_id.id}
        for value in (float('nan'), float('inf')):
            with self.subTest(model='revenue', value=value), self.assertRaises(UserError):
                self._as(self.env['mg.voyage.estimate.line']).with_context(
                    default_quantity=value).create(dict(line_values))
            with self.subTest(model='fuel', value=value), self.assertRaises(UserError):
                self._as(self.env['mg.voyage.estimate.bunker']).with_context(
                    default_port_tpd=value).create({
                        'estimate_id': estimate.id, 'product_id': self.bunker_product.id,
                        'unit_price': 1})

    def test_vessel_estimate_count_and_drilldown_respect_full_fixture_scope(self):
        visible = self._estimate()
        hidden_fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        hidden = self._estimate(fixture=hidden_fixture)
        # Read both actors without clearing cache: counts must be user-scoped.
        self.assertEqual(self._as(self.vessel).mg_estimate_count, 2)
        scoped_vessel = self._as(self.vessel, self.scoped)
        self.assertEqual(scoped_vessel.mg_estimate_count, 1)
        action = scoped_vessel.action_mg_voyage_estimates()
        studies = self._as(self.env['mg.voyage.estimate'], self.scoped).search(action['domain'])
        self.assertEqual(studies, visible)
        self.assertNotIn(hidden, studies)
        with self.assertRaises(AccessError):
            self._as(self.vessel_b, self.scoped).action_mg_voyage_estimates()

    def test_native_sequence_generates_distinct_estimate_references_without_name(self):
        self.assertNotEqual(self.company, self.env.ref('base.main_company'))
        self.assertFalse(self.env.ref('mg_voyage_estimation.sequence_mg_voyage_estimate').company_id)
        fixture = self._fixture()
        values = {'fixture_id': fixture.id, 'vessel_id': self.vessel.id,
            'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
            'estimate_date': fields.Date.today()}
        studies = self._as(self.env['mg.voyage.estimate']).create([dict(values), dict(values)])
        expected_prefix = 'EST/%s/' % fields.Date.today().year
        self.assertEqual(len(set(studies.mapped('name'))), 2)
        for study in studies:
            self.assertTrue(study.name.startswith(expected_prefix), study.name)
            self.assertNotEqual(study.name, 'New')
            self.assertEqual(study.company_id, self.company)
            self.assertEqual(study.partner_id, fixture.partner_id)

    def test_unavailable_estimate_sequence_fails_before_creating_unidentified_study(self):
        fixture = self._fixture()
        # Test configuration only: remove availability of this native sequence.
        # Business creation still executes entirely as the ordinary maker.
        self.env['ir.sequence'].sudo().search([
            ('code', '=', 'mg.voyage.estimate'),
            ('company_id', 'in', [False, self.company.id]),
        ]).write({'active': False})
        studies = self._as(self.env['mg.voyage.estimate'])
        before = studies.search_count([('fixture_id', '=', fixture.id)])
        with self.assertRaises(UserError):
            studies.create({'fixture_id': fixture.id, 'vessel_id': self.vessel.id,
                'company_id': self.company.id, 'currency_id': self.company.currency_id.id})
        self.assertEqual(studies.search_count([('fixture_id', '=', fixture.id)]), before)

    def test_fixture_customer_defaults_into_study_and_approved_customer_is_immutable(self):
        estimate = self._estimate()
        self.assertEqual(estimate.partner_id, estimate.fixture_id.partner_id)
        # An explicit draft assumption remains configurable and is captured by
        # independent approval, rather than silently reverting to its default.
        estimate.write({'partner_id': self.partner_b.id})
        self.assertEqual(estimate.partner_id, self.partner_b)
        self._approve_estimate(estimate)
        snapshot = estimate.approval_snapshot_hash
        with self.assertRaises(UserError):
            estimate.write({'partner_id': estimate.fixture_id.partner_id.id})
        self.assertEqual(estimate.partner_id, self.partner_b)
        self.assertEqual(estimate.approval_snapshot_hash, snapshot)
        self.assertTrue(estimate.approval_valid)
