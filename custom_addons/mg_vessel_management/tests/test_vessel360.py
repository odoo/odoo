from datetime import timedelta
from psycopg2 import IntegrityError

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from .common import AgreementFixture


@tagged('post_install', '-at_install')
class TestVessel360(AgreementFixture, TransactionCase):
    def test_native_drilldowns_keep_vessel_filter_and_explicit_views(self):
        vessel = self._as(self.a)
        for method, model in (
            ('action_agreements', 'mg.vessel.agreement'), ('action_voyages', 'mg.voyage'),
            ('action_cargo_allocations', 'mg.voyage.cargo'),
            ('action_marine_equipment', 'maintenance.equipment'),
            ('action_maintenance_requests', 'maintenance.request'),
            ('action_current_crew', 'mg.vessel.crew.assignment'),
            ('action_operating_history', 'mg.vessel.history'),
        ):
            if self._as(self.env[model]).has_access('read'):
                action = getattr(vessel, method)()
                self.assertEqual(action['res_model'], model)
                self.assertEqual(action['views'], [(False, 'list'), (False, 'form')])
                self.assertTrue(action['domain'])
                self.assertEqual(action['context']['default_company_id'], self.company.id)
        with self.assertRaises(AccessError):
            self._as(self.b, self.scoped).action_voyages()

    def test_shared_agreement_is_not_counted_in_partial_vessel_scope(self):
        self._agreement(vessels=self.a | self.b)
        self.assertEqual(self._as(self.a).agreement_count, 1)
        restricted = self._as(self.a, self.scoped)
        self.assertEqual(restricted.agreement_count, 0)
        self.assertFalse(restricted.agreement_ids)

    def test_history_captures_new_management_fields_once_and_keeps_prior_values(self):
        before = len(self.a.history_ids)
        old = self.a.technical_condition
        self.a.write({'beneficial_owner_id': self.owner.id, 'ism_company_id': self.operator_partner.id,
                      'technical_condition': 'serviceable', 'technical_reference': 'SP03 approved survey'})
        self.assertEqual(len(self.a.history_ids), before + 1)
        previous = self.a.history_ids[0]
        self.assertEqual(previous.technical_condition, old)
        self.assertFalse(previous.beneficial_owner_id)
        self.a.write({'beneficial_owner_id': self.payer.id, 'technical_reference': 'SP03 updated survey'})
        self.assertEqual(self.a.history_ids[0].beneficial_owner_id, self.owner)
        self.assertEqual(self.a.history_ids[0].technical_reference, 'SP03 approved survey')
        with self.assertRaises(AccessError):
            self.a.history_ids[0].write({'technical_reference': 'Forged history'})

    def test_current_crew_excludes_future_assignments(self):
        employee = self.env['hr.employee'].create({'name': 'SP03 future crew fixture',
                                                    'company_id': self.company.id})
        rank = self.env['mg.reference.type'].create({'name': 'SP03 crew rank', 'code': '360-RANK',
            'kind': 'rank', 'company_id': self.company.id})
        self.env['mg.vessel.crew.assignment'].create({'vessel_id': self.a.id,
            'company_id': self.company.id, 'employee_id': employee.id, 'rank_id': rank.id,
            'date_start': fields.Date.today() + timedelta(days=30)})
        self.assertEqual(self._as(self.a).current_crew_count, 0)

    def test_store_drilldown_requires_native_permission_and_configured_root(self):
        vessel = self._as(self.a)
        with self.assertRaises(UserError):
            vessel.action_stock_locations()
        location = self.env['stock.location'].create({'name': 'SP03 vessel store root',
            'usage': 'internal', 'company_id': self.company.id})
        self.a.stock_location_id = location
        if not self._as(self.env['stock.location']).has_access('read'):
            with self.assertRaises(AccessError):
                vessel.action_stock_locations()
        self.maker.write({'group_ids': [Command.link(self.env.ref('stock.group_stock_user').id)]})
        self.assertEqual(vessel.action_stock_locations()['domain'][0], ('id', 'child_of', location.id))

    def test_analytic_drilldown_uses_native_all_plan_search_field(self):
        self.maker.write({'group_ids': [Command.link(self.env.ref('analytic.group_analytic_accounting').id)]})
        plan = self.env['account.analytic.plan'].create({'name': 'SP03 vessel cost dimension'})
        account = self.env['account.analytic.account'].create({'name': 'SP03 vessel analytic fixture',
            'plan_id': plan.id, 'company_id': self.company.id})
        self.a.analytic_account_id = account
        line = self.env['account.analytic.line'].with_context(analytic_plan_id=plan.id).create({
            'name': 'SP03 native analytic source', 'auto_account_id': account.id,
            'company_id': self.company.id, 'amount': -10})
        action = self._as(self.a).action_analytic_entries()
        self.assertIn(('auto_account_id', '=', account.id), action['domain'])
        visible = self._as(self.env['account.analytic.line']).search(action['domain'])
        self.assertIn(line, visible)

    def test_mmsi_identity_is_unique_and_referenced_vessels_are_archived(self):
        self.a.mmsi = '123456789'
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.b.mmsi = self.a.mmsi
        agreement = self._agreement()
        with self.assertRaises(UserError):
            self.a.unlink()
        self.assertEqual(agreement.vessel_ids, self.a)
