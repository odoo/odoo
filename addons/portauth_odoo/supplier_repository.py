"""Odoo persistence for an independently verified supplier receiver."""
from contextlib import contextmanager
import json
from odoo.exceptions import AccessError
from .supplier_scope import internal_scope


class OdooStore:
    def __init__(self, env, capability):
        self.env, self._capability = env, capability

    @contextmanager
    def transaction(self):
        # Serializes native order, receipt, and attempt updates. No commits: the
        # HTTP request owns the atomic business/evidence transaction.
        with self.env.cr.savepoint():
            yield self.env.cr

    def _scenario(self, namespace):
        scenario = self.env['portauth.supplier.scenario'].search([('namespace', '=', namespace)], limit=1)
        if scenario:
            self.env.cr.execute('SELECT id FROM portauth_supplier_scenario WHERE id = %s FOR UPDATE', [scenario.id])
            scenario.invalidate_recordset()
            scenario.order_id.invalidate_recordset()
        return scenario

    def supplier(self, db, namespace):
        scenario = self._scenario(namespace)
        if not scenario:
            return None
        order = scenario.order_id
        lines = order.order_line.filtered(lambda line: not line.display_type)
        data = dict(scenario.seed_json)
        if len(lines) != 1 or order.currency_id.name != data['currency']:
            raise AccessError('Supplier order no longer matches its isolated offer.')
        line = lines[0]
        # The verifier context is derived from real sales records, not a
        # caller's claimed amount/percentage or a simulated acceptance flag.
        data.update(unit_price=f'{line.price_unit:.2f}', quantity=int(line.product_uom_qty))
        if line.product_uom_qty != data['quantity'] or line.tax_ids or line.discount:
            raise AccessError('Unsupported supplier order quantities or charges.')
        return {'data': json.dumps(data), 'accepted': int(order.state in ('sale', 'done')),
                'remitted': int(bool(scenario.remittance_ids)),
                'payment': json.dumps(scenario.payment_json) if scenario.payment_json else None}

    def receipt(self, db, namespace, key):
        scenario = self._scenario(namespace)
        receipt = self.env['portauth.supplier.receipt'].search([('scenario_id', '=', scenario.id), ('key', '=', key)], limit=1)
        return {'fingerprint': receipt.fingerprint, 'response': json.dumps(receipt.response_json)} if receipt else None

    def record_attempt(self, db, namespace, key, result, audit_id, action):
        # Unknown/malformed namespaces may still have durable refusal evidence.
        self.env['portauth.supplier.attempt'].create({'namespace': namespace, 'key': key, 'action': action,
                                          'response_json': result, 'engine_audit_id': audit_id or False})

    def save_receipt(self, db, namespace, key, fingerprint, result):
        scenario = self._scenario(namespace)
        self.env['portauth.supplier.receipt'].create({'scenario_id': scenario.id, 'key': key,
                                          'fingerprint': fingerprint, 'response_json': result})

    def mutate(self, capability, namespace, action, body, *, db=None):
        if capability is not self._capability or db is not self.env.cr:
            raise AccessError('Supplier writes require verified receiver authorization.')
        scenario = self._scenario(namespace)
        with internal_scope(action, scenario.id):
            if action == 'accept':
                scenario.order_id.action_confirm()
            elif action == 'remit':
                payment = scenario.payment_json
                self.env['portauth.supplier.remittance'].create({
                    'scenario_id': scenario.id, 'order_id': scenario.order_id.id,
                    'payment_ref': payment['payment_ref'], 'bill_ref': payment['bill_ref'],
                    'amount': float(payment['amount']), 'currency_id': scenario.order_id.currency_id.id,
                    'journal_code': payment['journal_code']})
            else:
                raise AccessError('Unknown supplier action.')
