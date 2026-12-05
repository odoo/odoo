from unittest.mock import Mock
from datetime import datetime, timezone

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.addons.portauth_odoo.portauth_chain.supplier_receiver import Receiver
from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult
from odoo.addons.portauth_odoo.portauth_chain.fixtures import build_valid_chain
from odoo.addons.portauth_odoo.portauth_chain.keys import KEY_NAMES, generate_private_jwk, kid_for
from odoo.addons.portauth_odoo.portauth_chain.profiles import AuthorizationContext
from ..supplier_repository import OdooStore


@tagged('post_install', '-at_install')
class TestSupplierOdoo(TransactionCase):
    def setUp(self):
        super().setUp()
        self.model = self.env['portauth.supplier.scenario']
        self.seed = dict(namespace='native-test', po_ref='PO-native', line_id='1', offer_id='Q-049',
                         buyer_product_id='22', original_price='50.00', unit_price='52.45', quantity=100,
                         currency='USD', vendor_ref='V-VENDOR', customer_ref='C-CALDWELL')
        self.model._seed(self.seed)
        self.scenario = self.model.search([('namespace', '=', self.seed['namespace'])])
        self.order = self.scenario.order_id
        signers = {name: generate_private_jwk(kid_for(name)) for name in KEY_NAMES}
        self.chain = build_valid_chain(signers, AuthorizationContext('PO-native', '1', 50, 'USD'),
                                       datetime.now(timezone.utc))[:2]
        self.verifier = Mock(return_value=AuthorizationResult(True, 'real-verifier-fixture',
                                response={'decision': 'allow', 'auditRecordId': 'real-verifier-fixture'}))
        self.receiver = Receiver(None, engine_url='http://brenner-engine:3200', verifier=self.verifier,
                                 store_factory=lambda path, cap: OdooStore(self.env, cap))
        self.body = {k:self.seed[k] for k in ('namespace', 'po_ref', 'line_id', 'offer_id')}

    def accept(self, key='accept-key'):
        return self.receiver.handle('/order/accept', self.body, self.chain, key)

    def test_allow_confirms_actual_sales_order_and_persists_atomic_receipt(self):
        self.assertEqual(self.order.state, 'draft')
        status, result = self.accept()
        self.assertEqual((status, result['outcome']), (200, 'committed'))
        self.assertEqual(self.order.state, 'sale')
        self.assertEqual(self.order.amount_total, 5245)
        self.assertEqual(self.scenario._snapshot()['supplier_total'], '5245.00')
        self.assertEqual(self.env['portauth.supplier.receipt'].search_count([('scenario_id', '=', self.scenario.id)]), 1)
        call = self.verifier.call_args.kwargs
        self.assertEqual(call['engine_url'], 'http://brenner-engine:3200')
        self.assertEqual(call['context']['amount'], 5245)
        self.assertEqual(call['context']['productId'], '22')

    def test_policy_denial_is_durable_without_confirming_sales_order(self):
        self.verifier.return_value = AuthorizationResult(False, 'deny-audit', error='credential_revoked')
        status, result = self.accept()
        self.assertEqual((status, result['constraint']), (403, 'credential_revoked'))
        self.assertEqual(self.order.state, 'draft')
        attempt = self.env['portauth.supplier.attempt'].search([('key', '=', 'accept-key')])
        self.assertEqual(attempt.engine_audit_id, 'deny-audit')
        self.assertEqual(attempt.response_json['outcome'], 'denied')
        self.assertFalse(self.env['portauth.supplier.receipt'].search([('scenario_id', '=', self.scenario.id)]))

    def test_outage_never_confirms_or_creates_receipt(self):
        self.verifier.return_value = AuthorizationResult(False, 'outage-audit', error='tier1_revocation_unavailable')
        status, result = self.accept()
        self.assertEqual((status, result['status']), (503, 'ERROR'))
        self.assertEqual(self.order.state, 'draft')
        self.assertFalse(self.env['portauth.supplier.receipt'].search([('scenario_id', '=', self.scenario.id)]))

    def test_direct_confirmation_context_flag_and_model_writes_cannot_bypass(self):
        for order in (self.order, self.order.with_context(portauth_authorized=True)):
            with self.assertRaises(AccessError):
                order.action_confirm()
            with self.assertRaises(AccessError):
                order.write({'state': 'sale'})
            with self.assertRaises(AccessError):
                order.write({'portauth_supplier_scenario_id': False})
        with self.assertRaises(AccessError):
            self.order.order_line.write({'price_unit': 1})
        with self.assertRaises(AccessError):
            self.order.order_line.unlink()
        with self.assertRaises(AccessError):
            self.order.unlink()
        self.assertEqual(self.order.state, 'draft')

    def test_receipt_and_business_confirmation_rollback_together(self):
        try:
            with self.env.cr.savepoint():
                self.accept()
                raise RuntimeError('force rollback')
        except RuntimeError:
            pass
        self.order.invalidate_recordset()
        self.assertEqual(self.order.state, 'draft')
        self.assertFalse(self.env['portauth.supplier.receipt'].search([('scenario_id', '=', self.scenario.id)]))

    def test_repeat_uses_native_receipt_without_duplicate_order(self):
        first = self.accept()
        second = self.accept()
        self.assertEqual(first, second)
        self.assertEqual(self.verifier.call_count, 2)  # Still rechecks revocation.
        self.assertEqual(self.env['portauth.supplier.attempt'].search_count([('key', '=', 'accept-key')]), 2)
        self.assertEqual(self.env['portauth.supplier.receipt'].search_count([('scenario_id', '=', self.scenario.id)]), 1)

    def test_admin_observation_cannot_accept_an_order_or_create_remittance(self):
        payment = dict(namespace=self.scenario.namespace, payment_ref='PAY-1', bill_ref='1',
                       amount='5245.00', currency='USD', journal_code='BNK1')
        with self.assertRaises(ValidationError):
            self.scenario._record_payment(payment)
        self.accept()
        self.scenario._record_payment(payment)
        self.assertEqual(self.scenario._snapshot()['remittance_count'], 0)
        with self.assertRaises(AccessError):
            self.env['portauth.supplier.remittance'].create({'scenario_id': self.scenario.id,
                'order_id': self.order.id, 'payment_ref': 'PAY-1', 'bill_ref': '1', 'amount': 5245,
                'currency_id': self.order.currency_id.id, 'journal_code': 'BNK1'})
        with self.assertRaises(AccessError):
            self.scenario.write({'payment_json': {'amount': '0.01'}})

    def test_wrong_mutation_capability_is_rejected(self):
        with self.assertRaises(AccessError):
            self.receiver.store.mutate(object(), self.scenario.namespace, 'accept', self.body, db=self.env.cr)
        self.assertEqual(self.order.state, 'draft')

    def test_duplicate_namespace_and_resource_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.model._seed(dict(self.seed))
        with self.assertRaises(ValidationError):
            self.model._seed({**self.seed, 'namespace': 'different-namespace'})

    def test_revoked_replay_cannot_reuse_prior_allow(self):
        self.accept()
        self.verifier.return_value = AuthorizationResult(False, 'revoked-on-replay', error='credential_revoked')
        status, result = self.accept()
        self.assertEqual((status, result['constraint']), (403, 'credential_revoked'))
        self.assertEqual(self.order.state, 'sale')
        self.assertEqual(self.env['portauth.supplier.receipt'].search_count([('scenario_id', '=', self.scenario.id)]), 1)

    def test_context_defaults_cannot_create_managed_orders_or_lines(self):
        with self.assertRaises(AccessError):
            self.env['sale.order'].with_context(default_portauth_supplier_scenario_id=self.scenario.id).create({
                'partner_id': self.order.partner_id.id})
        with self.assertRaises(AccessError):
            self.env['sale.order.line'].with_context(default_order_id=self.order.id).create({
                'product_id': self.order.order_line.product_id.id, 'price_unit': 1, 'product_uom_qty': 1})
        self.assertEqual(len(self.order.order_line), 1)

    def test_remittance_is_a_real_native_record_and_replay_is_atomic(self):
        self.accept()
        payment = dict(namespace=self.scenario.namespace, payment_ref='PAY-1', bill_ref='1',
                       amount='5245.00', currency='USD', journal_code='BNK1')
        self.scenario._record_payment(payment)
        body = {**self.body, 'payment_ref': 'PAY-1', 'bill_ref': '1'}
        first = self.receiver.handle('/remittance', body, self.chain, 'remit-key')
        second = self.receiver.handle('/remittance', body, self.chain, 'remit-key')
        self.assertEqual(first[0], 200)
        self.assertEqual(first, second)
        self.assertEqual(len(self.scenario.remittance_ids), 1)
        self.assertEqual(self.scenario.remittance_ids.order_id, self.order)
        self.assertEqual(self.scenario.remittance_ids.amount, 5245)
        self.assertEqual(self.scenario._snapshot()['remittance_total'], '5245.00')

    def test_offer_preview_does_not_confirm_or_create_replay_receipt(self):
        status, result = self.receiver.handle('/order/check', self.body, self.chain, 'preview-key')
        self.assertEqual((status, result['outcome']), (200, 'checked'))
        self.assertEqual(self.order.state, 'draft')
        self.assertFalse(self.env['portauth.supplier.receipt'].search([('scenario_id', '=', self.scenario.id)]))
        self.verifier.return_value = AuthorizationResult(False, 'revoked-audit', error='credential_revoked')
        self.assertEqual(self.accept()[0], 403)
        self.assertEqual(self.order.state, 'draft')

    def test_denied_preview_leaves_supplier_order_unchanged(self):
        self.verifier.return_value = AuthorizationResult(False, 'preview-denied', error='signature_invalid')
        status, result = self.receiver.handle('/order/check', self.body, self.chain, 'preview-key')
        self.assertEqual((status, result['status']), (403, 'DENY'))
        self.assertEqual(self.order.state, 'draft')
        self.assertFalse(self.scenario.remittance_ids)

    def test_denied_preview_names_vendor_constraint(self):
        self.verifier.return_value = AuthorizationResult(False, 'vendor-denied', error='constraint_failed', response={
            'constraint_results': [{'pass': False, 'field': 'vendorRef', 'expected': 'V-OTHER', 'actual': 'V-VENDOR'}]})
        status, result = self.receiver.handle('/order/check', self.body, self.chain, 'wrong-vendor-preview')
        self.assertEqual((status, result['status'], result['constraint']), (403, 'DENY', 'vendorRef'))
        self.assertEqual(self.order.state, 'draft')

    def test_denial_names_stateful_constraint_from_all_engine_shapes(self):
        for key in ('statefulConstraintResults', 'statefulResults', 'stateful_results'):
            with self.subTest(key=key):
                self.verifier.return_value = AuthorizationResult(False, 'cumulative-denied',
                    error='stateful_limit_exceeded', response={key: [{
                        'type': 'CumulativeLimitConstraint', 'field': 'committedAmount',
                        'pass': False, 'expected': '<= 5245', 'actual': 10490}]})
                status, result = self.receiver.handle('/order/check', self.body, self.chain, 'cumulative-' + key)
                self.assertEqual((status, result['status'], result['constraint']),
                                 (403, 'DENY', 'committedAmount'))

    def test_preview_does_not_reserve_committed_amount_but_accept_does(self):
        self.receiver.handle('/order/check', self.body, self.chain, 'preview-amount')
        self.assertEqual(self.verifier.call_args.kwargs['context']['committedAmount'], 0)
        self.accept('accept-amount')
        self.assertEqual(self.verifier.call_args.kwargs['context']['committedAmount'], 5245.0)
