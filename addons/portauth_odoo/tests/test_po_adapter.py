import json
from unittest.mock import patch
import itertools
import json

from odoo.exceptions import AccessError
from odoo.addons.portauth_odoo import guard, ingress
from odoo.addons.portauth_odoo.chain_header import decode_chain

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult

from .common import IngressCase


class TestPOLineAdapter(IngressCase):
    def setUp(self):
        super().setUp()
        self.write_keys = itertools.count(1)

    def allow(self, **kwargs):
        return AuthorizationResult(True, "audit-allow")

    def enforce_price(self, **kwargs):
        context = kwargs["context"]
        if context["priceIncreasePct"] > 5:
            return AuthorizationResult(False, "audit-price-denied", error="constraint_failed", response={
                "constraintResults": [{"type": "NumericLimitConstraint", "field": "priceIncreasePct",
                    "pass": False, "expected": "lte 5", "actual": context["priceIncreasePct"]}]})
        return self.allow()

    def write(self, vals, *, context=None):
        body = {"ids": [self.line.id], "vals": vals}
        if context is not None:
            body["context"] = context
        return self.call(self.agent_key, "purchase.order.line", "write", body,
                         chain=self.valid_chain(), key=f"po-attempt-{next(self.write_keys)}")

    def assert_price(self, price):
        self.line.invalidate_recordset()
        self.assertAlmostEqual(self.line.price_unit, price)

    def test_4_9_percent_is_persisted(self):
        self.patch(guard, "authorize", self.enforce_price)
        response = self.write({"price_unit": 52.45})
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_price(52.45)

    def test_authenticated_agent_can_look_up_native_evidence_without_mutation_headers(self):
        self.patch(guard, "authorize", self.allow)
        response = self.write({"price_unit": 52.45})
        self.assertEqual(response.status_code, 200, response.text)
        lookup = self.call(self.agent_key, "portauth.decision", "lookup_native", {
            "idempotency_key": self.idempotency_key("po-attempt-1"),
        })
        self.assertEqual(lookup.status_code, 200, lookup.text)
        native = lookup.json()
        self.assertEqual(native["status"], "PERMIT")
        self.assertEqual(native["audit_record_id"], "audit-allow")
        self.assertNotEqual(native["decision_id"], native["audit_record_id"])
        # HttpCase deliberately shares one transaction across requests, so its
        # post-commit callback cannot fire until the case ends. Lifecycle tests
        # use real commits and assert the committed outcome separately.
        self.assertEqual(native["outcome"], "pending")

    def test_7_8_percent_is_denied_with_audit_and_constraint(self):
        self.patch(guard, "authorize", self.enforce_price)
        response = self.write({"price_unit": 53.90})
        self.assertEqual(response.status_code, 403, response.text)
        for fragment in ("audit-price-denied", "priceIncreasePct", "7.8"):
            self.assertIn(fragment, response.json()["message"])
        self.assert_price(50)

    def test_third_sequential_two_percent_amendment_is_denied(self):
        self.patch(guard, "authorize", self.enforce_price)
        for price in (51.00, 52.02):
            response = self.write({"price_unit": price})
            self.assertEqual(response.status_code, 200, response.text)
        response = self.write({"price_unit": 53.0604})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn("6.1208", response.json()["message"])
        self.assert_price(52.02)

    def test_real_state_overrides_forged_context(self):
        seen = []

        def verifier(**kwargs):
            seen.append(kwargs)
            return self.allow()

        self.patch(guard, "authorize", verifier)
        response = self.write({"price_unit": 52.45}, context={
            "vendorRef": "FAKE", "amount": 0, "priceIncreasePct": 0,
            "presenterId": "agent:buyer-coordinator", "skip_portauth": True,
            "authorizationContext": {"originalPrice": 1000}})
        self.assertEqual(response.status_code, 200, response.text)
        sent = seen[0]
        self.assertEqual(sent["presenter_id"], "agent:buyer-procurement")
        self.assertEqual(sent["context"]["vendorRef"], "V-VENDOR")
        self.assertEqual(sent["context"]["authorizationContext"]["originalPrice"], 50)
        self.assertAlmostEqual(sent["context"]["priceIncreasePct"], 4.9)
        self.assertGreater(sent["context"]["amount"], 0)
        self.assertEqual(sent["context"]["committedAmount"], sent["context"]["amount"])

    def test_demo_agent_cannot_rewrite_the_trusted_vendor_reference(self):
        vendor = self.line.order_id.partner_id
        with self.assertRaises(AccessError):
            vendor.with_user(self.agent).write({"ref": "V-OTHER"})
        vendor.invalidate_recordset()
        self.assertEqual(vendor.ref, "V-VENDOR")

    def test_unsupported_fields_batches_and_product_without_price_deny(self):
        with patch.object(guard, "authorize") as verifier:
            for vals in (None, "price_unit", ["price_unit"], {"product_qty": 100}, {"discount": 90}, {"tax_ids": [(5, 0, 0)]},
                         {"product_id": self.line.product_id.id}, {"price_unit": True}):
                response = self.write(vals)
                self.assertEqual(response.status_code, 403, response.text)
            response = self.call(self.agent_key, "purchase.order.line", "write",
                {"ids": [], "vals": {"price_unit": 52}}, chain=self.valid_chain(), key="empty")
            self.assertEqual(response.status_code, 403, response.text)
            verifier.assert_not_called()
        self.assert_price(50)

    def test_parent_order_nested_write_reaches_guard(self):
        self.patch(guard, "authorize", self.enforce_price)
        response = self.call(self.agent_key, "purchase.order", "write", {
            "ids": [self.line.order_id.id], "vals": {"order_line": [(1, self.line.id, {"price_unit": 53.9})]},
        }, chain=self.valid_chain(), key="nested")
        self.assertEqual(response.status_code, 403, response.text)
        self.assert_price(50)

    def test_parent_order_cannot_append_unverified_lines_after_authorized_edit(self):
        def verifier(**kwargs):
            if kwargs["context"]["amount"] > 12000:
                return AuthorizationResult(False, "audit-amount", error="constraint_failed", response={
                    "constraintResults": [{"pass": False, "field": "amount", "expected": "lte 12000",
                                           "actual": kwargs["context"]["amount"]}]})
            return self.allow()

        self.patch(guard, "authorize", verifier)
        response = self.call(self.agent_key, "purchase.order", "write", {
            "ids": [self.line.order_id.id], "vals": {"order_line": [
                (1, self.line.id, {"price_unit": 52.45}),
                (0, 0, {"product_id": self.line.product_id.id, "name": "Unverified extra line",
                        "product_qty": 1, "product_uom_id": self.line.product_uom_id.id,
                        "price_unit": 15000, "date_planned": "2026-10-28 12:00:00"}),
            ]},
        }, chain=self.valid_chain(), key="mixed-nested")
        self.assertEqual(response.status_code, 403, response.text)
        self.assert_price(50)
        self.line.order_id.invalidate_recordset()
        self.assertEqual(len(self.line.order_id.order_line), 1)

    def test_parent_order_cannot_change_other_state_with_an_authorized_line_edit(self):
        self.patch(guard, "authorize", self.allow)
        original = self.line.order_id.name
        response = self.call(self.agent_key, "purchase.order", "write", {
            "ids": [self.line.order_id.id], "vals": {"name": "PO-REPLACED", "order_line": [
                (1, self.line.id, {"price_unit": 52.45})]},
        }, chain=self.valid_chain(), key="nested-parent-change")
        self.assertEqual(response.status_code, 403, response.text)
        self.line.order_id.invalidate_recordset()
        self.assertEqual(self.line.order_id.name, original)
        self.assert_price(50)

    def test_single_nested_line_update_still_succeeds(self):
        self.patch(guard, "authorize", self.enforce_price)
        response = self.call(self.agent_key, "purchase.order", "write", {
            "ids": [self.line.order_id.id], "vals": {"order_line": [
                (1, self.line.id, {"price_unit": 52.45})]},
        }, chain=self.valid_chain(), key="single-nested")
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_price(52.45)

    def test_parent_order_rejects_other_command_forms_and_foreign_lines(self):
        other_order = self.line.order_id.copy()
        foreign_line = other_order.order_line[0]
        commands = ([], [(5, 0, 0)], [(6, 0, [self.line.id])], [(2, self.line.id, 0)],
                    [(4, foreign_line.id, 0)], [(1, foreign_line.id, {"price_unit": 52.45})],
                    [(True, self.line.id, {"price_unit": 52.45})], [(1, self.line.id)],
                    [(1, self.line.id, None)])
        with patch.object(guard, "authorize") as verifier:
            for command in commands:
                response = self.call(self.agent_key, "purchase.order", "write", {
                    "ids": [self.line.order_id.id], "vals": {"order_line": command},
                }, chain=self.valid_chain(), key="unsupported-nested")
                self.assertEqual(response.status_code, 403, response.text)
            verifier.assert_not_called()
        self.assert_price(50)
        foreign_line.invalidate_recordset()
        self.assertEqual(foreign_line.order_id, other_order)

    def test_tax_discount_and_other_lines_are_in_projected_total(self):
        tax = self.env["account.tax"].create({"name": "Guard purchase tax", "amount": 10,
            "type_tax_use": "purchase", "amount_type": "percent", "company_id": self.line.company_id.id})
        self.line.write({"product_qty": 2, "discount": 10, "tax_ids": [(6, 0, tax.ids)]})
        self.line.copy({"price_unit": 20, "product_qty": 1, "discount": 0, "tax_ids": [(5, 0, 0)]})
        seen = []

        def verifier(**kwargs):
            seen.append(kwargs["context"])
            return self.allow()

        headers = ingress.PortAuthHeaders(tuple(decode_chain(self.valid_chain())), "encoded", "amount-test")
        with patch.object(ingress, "current", return_value=headers), patch.object(guard, "authorize", verifier):
            self.line.with_user(self.agent).write({"price_unit": 52.45})
        self.assertAlmostEqual(seen[0]["amount"], 123.85)
        self.assertAlmostEqual(self.line.order_id.amount_total, 123.85)

    def test_product_substitution_uses_server_attributes(self):
        product = self.env.ref("portauth_odoo.product_ergonomic_keyboard")
        attribute = self.env["product.attribute"].create({"name": "Test layout"})
        value = self.env["product.attribute.value"].create({"name": "Ergonomic", "attribute_id": attribute.id})
        self.env["product.template.attribute.line"].create({"product_tmpl_id": product.product_tmpl_id.id,
            "attribute_id": attribute.id, "value_ids": [(6, 0, value.ids)]})
        seen = []

        def verifier(**kwargs):
            seen.append(kwargs["context"])
            return self.allow()

        self.patch(guard, "authorize", verifier)
        response = self.write({"product_id": product.id, "price_unit": 52.45})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(seen[0]["productId"], str(product.id))
        self.assertEqual(seen[0]["substituteAttributes"]["Test layout"], "Ergonomic")
        self.assertEqual(seen[0]["substituteAttributes"], {
            v.attribute_id.name: v.name for v in product.product_template_attribute_value_ids})
        self.line.invalidate_recordset()
        self.assertEqual(self.line.product_id, product)

    def test_projected_total_cap_denies_before_write(self):
        self.line.copy({"price_unit": 12000, "product_qty": 1, "tax_ids": [(5, 0, 0)]})

        def verifier(**kwargs):
            self.assertGreater(kwargs["context"]["amount"], 12000)
            return AuthorizationResult(False, "audit-amount", error="constraint_failed", response={
                "constraintResults": [{"pass": False, "field": "amount", "expected": "lte 12000",
                                       "actual": kwargs["context"]["amount"]}]})

        headers = ingress.PortAuthHeaders(tuple(decode_chain(self.valid_chain())), "encoded", "amount-cap")
        with patch.object(ingress, "current", return_value=headers), patch.object(guard, "authorize", verifier):
            with self.assertRaisesRegex(AccessError, "audit-amount.*constraint=amount"):
                self.line.with_user(self.agent).write({"price_unit": 52.45})
        self.assert_price(50)

    def test_recomputation_mismatch_rolls_back_even_if_error_is_caught(self):
        headers = ingress.PortAuthHeaders(tuple(decode_chain(self.valid_chain())), "encoded", "mismatch")
        self.patch(guard, "authorize", self.allow)
        # A mismatch between the priced candidate and Odoo's actual total cannot persist.
        with patch.object(ingress, "current", return_value=headers), patch.object(
                type(self.line), "_portauth_projected_total", return_value=1):
            with self.assertRaisesRegex(AccessError, "authorized_state_changed"):
                self.line.with_user(self.agent).write({"price_unit": 52.45})
        self.assert_price(50)

    def test_non_draft_order_denies_without_mutation(self):
        self.line.order_id.state = "sent"
        headers = ingress.PortAuthHeaders(tuple(decode_chain(self.valid_chain())), "encoded", "state")
        with patch.object(ingress, "current", return_value=headers), patch.object(guard, "authorize") as verifier:
            with self.assertRaisesRegex(AccessError, "unsupported_line_state"):
                self.line.with_user(self.agent).write({"price_unit": 52.45})
            verifier.assert_not_called()

    def test_offer_check_uses_guard_context_without_saving_or_issuing_receipt(self):
        verifier = self.patch(guard, "authorize", self.enforce_price)
        for price, expected in ((52.45, "PERMIT"), (53.90, "DENY")):
            response = self.call(self.agent_key, "purchase.order.line", "check_offer", {
                "ids": [self.line.id], "vals": {"price_unit": price}},
                chain=self.valid_chain(), key=f"offer-preview-{price}")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["status"], expected)
            self.assert_price(50)
        permit = self.env["portauth.decision"].sudo().search([
            ("idempotency_key", "=", self.idempotency_key("offer-preview-52.45"))], limit=1)
        denial = self.env["portauth.decision"].sudo().search([
            ("idempotency_key", "=", self.idempotency_key("offer-preview-53.9"))], limit=1)
        self.assertEqual((permit.verdict, permit.final_outcome), ("permit", "checked"))
        self.assertEqual((denial.verdict, denial.final_outcome), ("deny", "denied"))
        self.assertEqual(json.loads(permit.context_json)["committedAmount"], 0)
        self.assertFalse(permit.business_result_json)
        # A previous preview cannot be replayed as a business write.
        self.patch(guard, "authorize", lambda **kw: AuthorizationResult(False, "revoked-audit", error="credential_revoked"))
        response = self.write({"price_unit": 52.45})
        self.assertEqual(response.status_code, 403)
        self.assert_price(50)

    def test_offer_check_names_failed_vendor_constraint(self):
        denied = AuthorizationResult(False, "audit-vendor", error="constraint_failed", response={
            "constraintResults": [{"pass": False, "field": "vendorRef",
                                   "expected": "V-VENDOR", "actual": "V-OTHER"}]})
        with patch.object(guard, "authorize", return_value=denied):
            response = self.call(self.agent_key, "purchase.order.line", "check_offer", {
                "ids": [self.line.id], "vals": {"price_unit": 52.45}},
                chain=self.valid_chain(), key="offer-preview-wrong-vendor")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "DENY")
        self.assertEqual(response.json()["constraint"], "vendorRef")
        evidence = self.env["portauth.decision"].sudo().search([
            ("idempotency_key", "=", self.idempotency_key("offer-preview-wrong-vendor"))], limit=1)
        self.assertTrue(evidence)
        self.assertEqual((evidence.verdict, evidence.failing_constraint, evidence.final_outcome),
                         ("deny", "vendorRef", "denied"))
        self.assertEqual(evidence.engine_audit_id, "audit-vendor")
        self.assertIn(self.valid_chain()[0], evidence.chain_json)
        self.assert_price(50)

    def test_offer_check_requires_authentication_and_valid_headers(self):
        response = self.call(self.agent_key, "purchase.order.line", "check_offer", {
            "ids": [self.line.id], "vals": {"price_unit": 52.45}})
        self.assertEqual(response.status_code, 403)
        self.assert_price(50)
