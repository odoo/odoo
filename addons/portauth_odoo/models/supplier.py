import json
from decimal import Decimal
from urllib.parse import quote
from urllib.request import urlopen
import os

from odoo import api, Command, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.portauth_odoo.portauth_chain.values import identifier, money
from odoo.addons.portauth_odoo.portauth_chain.json_display import pretty_json
from ..supplier_scope import internal_scope, require_scope

SEED_FIELDS = {'namespace', 'po_ref', 'line_id', 'offer_id', 'original_price', 'unit_price',
               'buyer_product_id', 'quantity', 'currency', 'vendor_ref', 'customer_ref'}


class Scenario(models.Model):
    _name = 'portauth.supplier.scenario'
    _description = 'Isolated supplier transaction'
    _rec_name = 'namespace'
    _namespace_unique = models.Constraint('UNIQUE(namespace)', 'Supplier namespace already exists.')
    _resource_unique = models.Constraint('UNIQUE(po_ref, line_ref)', 'Supplier PO/line already exists.')
    namespace = fields.Char(required=True, index=True)
    seed_json = fields.Json(required=True)
    po_ref = fields.Char(compute='_compute_reference', store=True)
    line_ref = fields.Char(compute='_compute_reference', store=True)
    payment_json = fields.Json()
    seed_pretty_json = fields.Text(string='Formatted supplier offer', compute='_compute_pretty_json')
    payment_pretty_json = fields.Text(string='Formatted customer payment', compute='_compute_pretty_json')
    order_id = fields.Many2one('sale.order', readonly=True, ondelete='restrict')
    remittance_ids = fields.One2many('portauth.supplier.remittance', 'scenario_id', readonly=True)

    @api.depends('seed_json')
    def _compute_reference(self):
        for scenario in self:
            scenario.po_ref = (scenario.seed_json or {}).get('po_ref')
            scenario.line_ref = (scenario.seed_json or {}).get('line_id')

    @api.depends('seed_json', 'payment_json')
    def _compute_pretty_json(self):
        for scenario in self:
            scenario.seed_pretty_json = pretty_json(scenario.seed_json)
            scenario.payment_pretty_json = pretty_json(scenario.payment_json)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.is_admin():
            raise AccessError('Supplier setup is administrator-only.')
        return super().create(vals_list)

    def write(self, vals):
        for scenario in self:
            require_scope(scenario.ids, actions=('seed', 'observation'))
        return super().write(vals)

    def unlink(self):
        raise AccessError('Supplier namespaces and their evidence are retained.')

    @api.model
    def _seed(self, data):
        if not self.env.is_admin():
            raise AccessError('Supplier setup is administrator-only.')
        if not isinstance(data, dict) or set(data) != SEED_FIELDS:
            raise ValidationError('Invalid supplier seed fields.')
        for name in SEED_FIELDS - {'original_price', 'unit_price', 'quantity'}:
            identifier(data[name])
        if (data['currency'] != 'USD' or data['vendor_ref'] != 'V-VENDOR'
                or data['customer_ref'] != 'C-CALDWELL' or type(data['quantity']) is not int
                or not 1 <= data['quantity'] <= 100000 or money(data['original_price']) <= 0
                or money(data['unit_price']) <= 0):
            raise ValidationError('Unsupported supplier offer.')
        if self.search_count([('po_ref', '=', data['po_ref']), ('line_ref', '=', data['line_id'])]):
            raise ValidationError('Supplier PO/line already exists.')
        if self.search_count([('namespace', '=', data['namespace'])]):
            raise ValidationError('Supplier namespace already exists.')
        scenario = self.create({'namespace': data['namespace'], 'seed_json': dict(data)})
        with internal_scope('seed', scenario.id):
            currency = self.env.ref('base.USD')
            currency.active = True
            customer = self.env['res.partner'].create({
                'name': 'Caldwell Business Services [' + data['namespace'] + ']',
                'ref': data['customer_ref'], 'company_type': 'company'})
            product = self.env['product.product'].create({
                'name': 'Ergonomic USB keyboard [' + data['namespace'] + ']',
                'default_code': 'KEYBOARD-ERGONOMIC', 'type': 'consu', 'sale_ok': True,
                'list_price': float(data['unit_price']), 'taxes_id': [Command.clear()]})
            pricelist = self.env['product.pricelist'].search([('currency_id', '=', currency.id)], limit=1)
            if not pricelist:
                pricelist = self.env['product.pricelist'].create({'name': 'Supplier USD', 'currency_id': currency.id})
            order = self.env['sale.order'].create({
                'partner_id': customer.id, 'client_order_ref': data['po_ref'],
                'pricelist_id': pricelist.id, 'portauth_supplier_scenario_id': scenario.id,
                'order_line': [Command.create({'product_id': product.id,
                    'name': product.name, 'product_uom_qty': data['quantity'],
                    'product_uom_id': product.uom_id.id, 'price_unit': float(data['unit_price']),
                    'tax_ids': [Command.clear()]})]})
            scenario.order_id = order
        return {'seeded': True, 'namespace': scenario.namespace, 'sale_order_id': order.id}

    def _record_payment(self, data):
        self.ensure_one()
        if not self.env.is_admin() or set(data) != {'namespace', 'payment_ref', 'bill_ref', 'amount', 'currency', 'journal_code'}:
            raise AccessError('Invalid administrator payment observation.')
        for value in (data['namespace'], data['payment_ref'], data['bill_ref'], data['currency'], data['journal_code']):
            identifier(value)
        if (self.order_id.state not in ('sale', 'done') or data['namespace'] != self.namespace
                or data['currency'] != self.order_id.currency_id.name
                or money(data['amount']) != Decimal(f'{self.order_id.amount_total:.2f}')):
            raise ValidationError('Payment does not match the accepted sales order.')
        payment = {key: value for key, value in data.items() if key != 'namespace'}
        if self.payment_json and self.payment_json != payment:
            raise ValidationError('Observed payment cannot be replaced.')
        with internal_scope('observation', self.id):
            self.payment_json = payment
        return {'observed': True}

    def _snapshot(self):
        self.ensure_one()
        accepted = int(self.order_id.state in ('sale', 'done'))
        remittances = self.remittance_ids
        return {'order_count': accepted, 'remittance_count': len(remittances),
                'supplier_total': f'{self.order_id.amount_total if accepted else 0:.2f}',
                'remittance_total': f'{sum(remittances.mapped("amount")):.2f}'}

    def _export(self):
        self.ensure_one()
        attempts = self.env['portauth.supplier.attempt'].search([('namespace', '=', self.namespace)], order='id')
        logical, records, audit_ids = {}, [], set()
        for attempt in attempts:
            response = dict(attempt.response_json)
            logical[attempt.key] = {'receiver': 'Brenner', 'idempotency_key': attempt.key,
                                    'action': attempt.action, **response}
            records.append({'id': attempt.id, 'action': attempt.action, 'idempotency_key': attempt.key,
                            'evaluated_audit_id': attempt.engine_audit_id or None, **response})
            if attempt.engine_audit_id:
                audit_ids.add(attempt.engine_audit_id)
        engine = os.environ.get('PORTAUTH_ENGINE_URL', 'http://portauth-engine:3200').rstrip('/')
        exports = {}
        for audit_id in sorted(audit_ids):
            with urlopen(engine + '/audit/records/' + quote(audit_id, safe=''), timeout=5) as response:
                exports[audit_id] = json.load(response)
        return {'decisions': list(logical.values()), 'supplier_attempts': records,
                'engine_exports': exports, 'engine_exports_complete': True,
                'odoo': {'sale_order_id': self.order_id.id, 'sale_order_name': self.order_id.name,
                         'sale_order_state': self.order_id.state, 'remittance_ids': self.remittance_ids.ids}}


class Remittance(models.Model):
    _name = 'portauth.supplier.remittance'
    _description = 'Authorized supplier remittance notification'
    _scenario_unique = models.Constraint('UNIQUE(scenario_id)', 'One remittance per supplier order.')
    scenario_id = fields.Many2one('portauth.supplier.scenario', required=True, ondelete='restrict', readonly=True)
    order_id = fields.Many2one('sale.order', required=True, ondelete='restrict', readonly=True)
    payment_ref = fields.Char(required=True, readonly=True)
    bill_ref = fields.Char(required=True, readonly=True)
    amount = fields.Monetary(required=True, readonly=True)
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    journal_code = fields.Char(required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            require_scope([vals.get('scenario_id')], actions=('remit',))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError('Authorized remittance notifications are immutable.')

    def unlink(self):
        raise AccessError('Authorized remittance notifications are retained.')


class Receipt(models.Model):
    _name = 'portauth.supplier.receipt'
    _description = 'Atomic supplier execution receipt'
    _key_unique = models.Constraint('UNIQUE(scenario_id, key)', 'Supplier receipt key already exists.')
    scenario_id = fields.Many2one('portauth.supplier.scenario', required=True, ondelete='restrict')
    key = fields.Char(required=True, index=True)
    fingerprint = fields.Char(required=True)
    response_json = fields.Json(required=True)


class Attempt(models.Model):
    _name = 'portauth.supplier.attempt'
    _description = 'Supplier authorization attempt'
    namespace = fields.Char(required=True, index=True)
    key = fields.Char(required=True, index=True)
    action = fields.Selection([('accept', 'Accept order'), ('remit', 'Record remittance')], required=True)
    response_json = fields.Json(required=True)
    response_pretty_json = fields.Text(string='Formatted authorization response', compute='_compute_response_pretty_json')
    engine_audit_id = fields.Char(index=True)

    @api.depends('response_json')
    def _compute_response_pretty_json(self):
        for attempt in self:
            attempt.response_pretty_json = pretty_json(attempt.response_json)
