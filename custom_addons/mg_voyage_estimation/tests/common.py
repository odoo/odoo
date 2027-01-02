"""Explicit commercial policies and deterministic maritime calculation inputs."""
from datetime import timedelta

from odoo import Command, fields

from odoo.addons.mg_chartering.tests.common import CharterFixture


class EstimateFixture(CharterFixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.port_category, cls.broker_category, cls.opex_category = cls.env['mg.reference.type'].create([
            {'name': 'SP04 estimate port costs', 'code': 'SP04-EST-PORT', 'kind': 'cost',
             'company_id': cls.company.id},
            {'name': 'SP04 estimate brokerage', 'code': 'SP04-EST-BROKER', 'kind': 'cost',
             'company_id': cls.company.id},
            {'name': 'SP04 estimate operating cost', 'code': 'SP04-EST-OPEX', 'kind': 'cost',
             'company_id': cls.company.id},
        ])
        cls.bunker_product = cls.env['product.product'].create({
            'name': 'SP04 estimate fuel product', 'type': 'consu',
            'company_id': cls.company.id,
        })
        cls.tce_policy = cls.env['mg.voyage.tce.policy'].with_user(cls.manager).with_context(
            allowed_company_ids=cls.company.ids).create({
                'name': 'SP04 explicit gross TCE definition',
                'company_id': cls.company.id,
                'definition': 'Revenue less fuel, port costs and brokerage, divided by all voyage days.',
                'denominator': 'total_days', 'include_bunker': True,
                'cost_category_ids': [Command.set((cls.port_category | cls.broker_category).ids)],
                'effective_from': fields.Date.today() - timedelta(days=30),
                'effective_until': fields.Date.today() + timedelta(days=365),
            })
        cls.estimate_policy = cls.env['mg.approval.policy'].create({
            'name': 'SP04 explicit estimate authority', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.voyage.estimate'),
            'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1,
        })

    def _estimate(self, fixture=None, populate=True, user=None, **overrides):
        fixture = fixture or self._fixture()
        values = {
            'name': 'SP04 original estimate', 'company_id': self.company.id,
            'fixture_id': fixture.id, 'vessel_id': self.vessel.id,
            'estimate_date': fields.Date.today(), 'currency_id': self.company.currency_id.id,
            'tce_policy_id': self.tce_policy.id,
            'laden_distance_nm': 240, 'ballast_distance_nm': 120,
            'laden_speed_knots': 10, 'ballast_speed_knots': 10,
            'loading_days': 2, 'discharging_days': 1, 'waiting_days': .5,
            'other_port_days': 0, 'cargo_tonnes': 1000,
        }
        values.update(overrides)
        estimate = self._as(self.env['mg.voyage.estimate'], user or self.maker).create(values)
        if populate:
            self._as(self.env['mg.voyage.estimate.bunker'], user or self.maker).create({
                'estimate_id': estimate.id, 'product_id': self.bunker_product.id,
                'sea_laden_tpd': 12, 'sea_ballast_tpd': 10, 'port_tpd': 2, 'unit_price': 500,
            })
            lines = [
                ('revenue', 'freight', False, 'Freight', 'tonnes', 1, 50),
                ('revenue', 'other', False, 'Additional service revenue', 'fixed', 1, 1000),
                ('voyage_cost', False, self.port_category.id, 'Port services', 'fixed', 1, 3000),
                ('voyage_cost', False, self.broker_category.id, 'Brokerage', 'fixed', 1, 1000),
                ('operating_cost', False, self.opex_category.id, 'Daily operating cost', 'days', 1, 1000),
            ]
            self._as(self.env['mg.voyage.estimate.line'], user or self.maker).create([
                {'estimate_id': estimate.id, 'line_type': kind, 'revenue_kind': revenue,
                 'cost_category_id': category, 'description': description,
                 'quantity_basis': basis, 'quantity': quantity, 'unit_price': price,
                 'currency_id': estimate.currency_id.id}
                for kind, revenue, category, description, basis, quantity, price in lines
            ])
        return estimate

    def _approve_estimate(self, estimate):
        self._as(estimate).action_submit()
        self._as(estimate, self.approver).action_approve()
        self.assertEqual(estimate.state, 'approved')
        self.assertTrue(estimate.approval_valid)
        return estimate

    def _revision(self, estimate, kind='forecast', user=None, **factors):
        wizard = self._as(self.env['mg.voyage.estimate.revision'], user or self.maker).create({
            'estimate_id': estimate.id, 'revision_kind': kind,
            'estimate_date': estimate.estimate_date, 'reason': 'SP04 sensitivity or forecast review',
            **factors,
        })
        action = wizard.action_create()
        self.assertEqual(action['res_model'], 'mg.voyage.estimate')
        return self._as(self.env['mg.voyage.estimate'].browse(action['res_id']), user or self.maker)
