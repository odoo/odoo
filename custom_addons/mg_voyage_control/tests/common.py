"""Isolated native voyage fixtures with explicit independent test authority."""
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import new_test_user


class VoyageFixture:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'SP05 isolated operations fixture'})
        cls.foreign_company = cls.env['res.company'].create({'name': 'SP05 foreign legal entity'})
        values = {'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)]}
        users = 'mg_chartering.group_chartering_user,sales_team.group_sale_salesman_all_leads'
        cls.maker = new_test_user(cls.env, login='sp05_voyage_maker', groups=users, **values)
        cls.approver = new_test_user(cls.env, login='sp05_voyage_approver', groups=users, **values)
        cls.manager = new_test_user(cls.env, login='sp05_voyage_manager',
            groups='mg_chartering.group_chartering_manager,mg_vessel_management.group_agreement_manager', **values)
        cls.scoped = new_test_user(cls.env, login='sp05_scoped_operator',
            groups='mg_chartering.group_chartering_manager,mg_maritime_security.group_vessel_restricted', **values)
        cls.customer = cls.partner = cls.env['res.partner'].create({
            'name': 'SP05 native customer', 'company_id': cls.company.id})
        cls.vessel_type = cls.env['mg.vessel.type'].create({
            'name': 'SP05 General Cargo', 'company_id': cls.company.id,
            'block_critical_maintenance': False})
        cls.vessel, cls.vessel_b = cls.env['mg.vessel'].create([
            {'name': 'SP05 operations vessel A', 'code': 'SP05-OPS-A',
             'company_id': cls.company.id, 'vessel_type_id': cls.vessel_type.id,
             'operational_state': 'available', 'dwt': 1000},
            {'name': 'SP05 operations vessel B', 'code': 'SP05-OPS-B',
             'company_id': cls.company.id, 'vessel_type_id': cls.vessel_type.id,
             'operational_state': 'available', 'dwt': 1000},
        ])
        cls.scoped.write({'mg_allowed_vessel_ids': [Command.set(cls.vessel.ids)]})
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'SP05 loading port', 'code': 'SP05-LOAD', 'kind': 'port',
             'country_id': cls.env.ref('base.tr').id, 'company_id': cls.company.id},
            {'name': 'SP05 discharge port', 'code': 'SP05-DISCH', 'kind': 'port',
             'country_id': cls.env.ref('base.my').id, 'company_id': cls.company.id},
        ])
        cls.shipment = cls.env['mg.shipment'].create({
            'company_id': cls.company.id, 'partner_id': cls.customer.id,
            'origin_id': cls.origin.id, 'destination_id': cls.destination.id})
        cls.policy = cls.env['mg.approval.policy'].create({
            'name': 'SP05 explicit voyage authorization', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})
        cls.product = cls.env['product.product'].create({
            'name': 'SP05 native freight service', 'type': 'service',
            'invoice_policy': 'order', 'taxes_id': [Command.clear()]})

    def _as(self, record, user=None):
        return record.with_user(user or self.maker).with_context(allowed_company_ids=self.company.ids)

    def _voyage(self, with_legs=True, with_cargo=True, user=None, **extra):
        start = fields.Datetime.now() - timedelta(days=1)
        values = {'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
            'partner_id': self.customer.id, 'vessel_id': self.vessel.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=3),
            'distance_nm': 120, 'amount': 100, 'voyage_type': 'laden'}
        values.update(extra)
        voyage = self._as(self.env['mg.voyage'], user).create(values)
        if with_legs:
            self._as(self.env['mg.voyage.leg'], user).create({
                'voyage_id': voyage.id, 'company_id': voyage.company_id.id,
                'origin_id': voyage.origin_id.id, 'destination_id': voyage.destination_id.id,
                'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end,
                'distance_nm': voyage.distance_nm})
        if with_cargo:
            self._as(self.env['mg.voyage.cargo'], user).create({
                'voyage_id': voyage.id, 'company_id': voyage.company_id.id,
                'shipment_id': self.shipment.id, 'description': 'SP05 General Cargo allocation',
                'weight_tonnes': 100, 'volume_m3': 150})
        return voyage

    def _approve(self, voyage):
        if voyage.state == 'draft':
            voyage.action_plan()
        if voyage.state in ('planned', 'rejected'):
            voyage.action_submit()
        self._as(voyage, self.approver).action_approve()
        self.assertEqual(voyage.state, 'approved')
        return voyage

    def _ready(self, voyage):
        if voyage.state != 'approved':
            self._approve(voyage)
        voyage.action_ready()
        self.assertEqual(voyage.state, 'ready')
        return voyage

    def _start(self, voyage):
        if voyage.state != 'ready':
            self._ready(voyage)
        voyage.action_start()
        self.assertEqual(voyage.state, 'in_progress')
        return voyage

    def _port_call(self, voyage, **extra):
        values = {'voyage_id': voyage.id, 'company_id': voyage.company_id.id,
            'port_id': voyage.origin_id.id, 'planned_start': voyage.planned_start,
            'planned_end': voyage.planned_start + timedelta(hours=1)}
        values.update(extra)
        return self._as(self.env['mg.voyage.port.call']).create(values)

    def _fixture(self, vessels=None):
        vessels = self.vessel if vessels is None else vessels
        quote = self._as(self.env['sale.order']).create({
            'company_id': self.company.id, 'partner_id': self.customer.id,
            'user_id': self.maker.id, 'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom_qty': 100,
                'price_unit': 10, 'tax_ids': [Command.clear()]})]})
        return self._as(self.env['mg.charter.fixture']).create({
            'sale_order_id': quote.id, 'vessel_ids': [Command.set(vessels.ids)],
            'laycan_from': fields.Date.today() - timedelta(days=30),
            'laycan_to': fields.Date.today() + timedelta(days=30), 'cargo_tonnes': 100})
