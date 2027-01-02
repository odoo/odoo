from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError
from odoo.addons.portauth_odoo import guard

from .finance_common import FinanceCase


class TestBillPost(FinanceCase):
    def setUp(self):
        super().setUp()
        self.patch(guard, "authorize", self.engine_double)

    def post(self, ids, *, chain=None, context=None, role="ap", key="post-attempt"):
        body = {"ids": ids}
        if context is not None:
            body["context"] = context
        if chain is None:
            chain = self.chain(self.scenario, leaf="d2")
        return self.call(role, "account.move", "action_post", body, key, chain=chain)

    def bill_values(self, bill):
        bill.invalidate_recordset()
        bill.invoice_line_ids.invalidate_recordset()
        lines = bill.invoice_line_ids.filtered(lambda line: line.display_type == "product")
        return (bill.state, bill.amount_total,
                [(line.product_id.id, line.quantity, line.price_unit) for line in lines])

    def assert_denied(self, response, fragment):
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn(fragment, response.json()["message"])

    def assert_draft(self, bill, total=5245.0):
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "draft")
        self.assertEqual(bill.amount_total, total)

    def test_matching_bill_posts_with_derived_context(self):
        self.amend(self.scenario)
        bill, line = self.scenario.bill, self.scenario.line
        response = self.post([bill.id])
        self.assertEqual(response.status_code, 200, response.text)
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(len(self.verifier_calls), 1)
        sent = self.verifier_calls[0]
        self.assertEqual(sent["operation"], "vendor_bill:post")
        self.assertEqual(sent["resource"], f"/vendor-bills/{bill.id}")
        self.assertEqual(sent["presenter_id"], "agent:buyer-ap")
        context = dict(sent["context"])
        self.assertNotIn("action", context)
        self.assertNotIn("resource", context)
        self.assertAlmostEqual(context.pop("priceIncreasePct"), 4.9)
        self.assertEqual(context, {
            "vendorRef": "V-VENDOR", "amount": 5245.0,
            "productId": str(self.scenario.binding["substitute_product_id"]),
            "authorizationContext": {"poId": self.scenario.po.name, "lineId": str(line.id),
                                     "originalPrice": 50.0, "currency": "USD"},
            "billId": str(bill.id),
        })

    def test_amount_over_credential_limit_denied_unchanged(self):
        self.amend(self.scenario)
        response = self.post([self.scenario.bill.id],
                             chain=self.chain(self.scenario, leaf="d2", root_amount_cap=5000))
        self.assert_denied(response, "amount")
        self.assert_draft(self.scenario.bill)

    def test_expired_d2_posting_window_denied(self):
        self.amend(self.scenario)
        response = self.post([self.scenario.bill.id], chain=self.chain(self.scenario, leaf="d2", expired=True))
        self.assert_denied(response, "credential_expired")
        self.assert_draft(self.scenario.bill)

    def test_bill_bound_to_other_bill_denied(self):
        self.amend(self.scenario)
        chain = self.chain(self.scenario, leaf="d2", bill_id=str(self.other.bill.id))
        response = self.post([self.scenario.bill.id], chain=chain)
        self.assert_denied(response, "billId")
        self.assert_draft(self.scenario.bill)

    def test_bill_of_other_po_denied(self):
        self.amend(self.other)
        response = self.post([self.other.bill.id])
        self.assert_denied(response, "authorizationContext")
        self.assertEqual(len(self.verifier_calls), 1)
        self.assert_draft(self.other.bill)

    def test_leaf_without_bill_binding_refused_before_verifier(self):
        self.amend(self.scenario)
        response = self.post([self.scenario.bill.id], chain=self.chain(self.scenario, leaf="d2", bill_id=None))
        self.assert_denied(response, "bill_binding_missing")
        self.assertEqual(self.verifier_calls, [])
        self.assert_draft(self.scenario.bill)

    def test_relationship_mismatches_refused_unchanged(self):
        bill, other_bill = self.scenario.bill, self.other.bill

        def other_vendor():
            self.amend(self.scenario)
            vendor = self.env["res.partner"].create({"name": "Other vendor", "ref": "V-OTHER", "supplier_rank": 1})
            bill.partner_id = vendor
            return [bill.id]

        def euro_bill():
            self.amend(self.scenario)
            self.env.ref("base.EUR").active = True
            bill.currency_id = self.env.ref("base.EUR")
            return [bill.id]

        def bill_price():
            self.amend(self.scenario)
            bill.invoice_line_ids.filtered(lambda line: line.display_type == "product").price_unit = 53.90
            return [bill.id]

        def po_not_amended():
            return [bill.id]

        def already_posted():
            self.amend(self.scenario)
            bill.action_post()
            return [bill.id]

        def batch():
            self.amend(self.scenario)
            self.amend(self.other)
            return [bill.id, other_bill.id]

        def customer_invoice():
            self.amend(self.scenario)
            invoice = self.env["account.move"].create({
                "move_type": "out_invoice", "partner_id": bill.partner_id.id,
                "invoice_line_ids": [Command.create({"name": "Not a vendor bill", "quantity": 1, "price_unit": 10})],
            })
            return [invoice.id]

        cases = (
            (other_vendor, "bill_vendor_mismatch"), (euro_bill, "bill_currency_mismatch"),
            (bill_price, "bill_po_mismatch"), (po_not_amended, "bill_po_mismatch"),
            (already_posted, "unsupported_bill_state"), (batch, "unsupported_bill_batch"),
            (customer_invoice, "unsupported_move_type"),
        )
        for setup, reason in cases:
            with self.subTest(reason=reason, case=setup.__name__):
                # Each case starts from the class fixture; the savepoint undoes its setup.
                savepoint = self.env.cr.savepoint()
                try:
                    ids = setup()
                    moves = self.env["account.move"].browse(ids)
                    before = [self.bill_values(move) for move in moves]
                    self.verifier_calls.clear()
                    response = self.post(ids)
                    self.assert_denied(response, reason)
                    self.assertEqual(self.verifier_calls, [])
                    self.assertEqual([self.bill_values(move) for move in moves], before)
                finally:
                    savepoint.close(rollback=True)
                    self.env.invalidate_all()

    def test_forged_rpc_context_is_ignored(self):
        self.amend(self.scenario)
        bill = self.scenario.bill
        response = self.post([bill.id], context={"skip_portauth": True, "billId": "1", "amount": 0})
        self.assertEqual(response.status_code, 200, response.text)
        context = self.verifier_calls[0]["context"]
        self.assertEqual(context["billId"], str(bill.id))
        self.assertEqual(context["amount"], 5245.0)
        self.assertEqual(context["vendorRef"], "V-VENDOR")
        self.assertAlmostEqual(context["priceIncreasePct"], 4.9)
        self.assertEqual(context["authorizationContext"]["poId"], self.scenario.po.name)
        self.assertEqual(set(context), {"vendorRef", "amount", "priceIncreasePct", "productId",
                                        "authorizationContext", "billId"})

    def test_rpc_context_flags_do_not_reach_the_post(self):
        from odoo.addons.portauth_odoo.models.account_move import AccountMove

        self.amend(self.scenario)
        bill = self.scenario.bill
        original = AccountMove._portauth_post
        seen = []

        def recording(move, headers):
            seen.append(dict(move.env.context))
            return original(move, headers)

        with patch.object(AccountMove, "_portauth_post", recording):
            response = self.post([bill.id], context={
                "disable_abnormal_invoice_detection": False, "portauth_junk_flag": True,
                "skip_account_deprecation_check": True, "lang": "en_US"})
        self.assertEqual(response.status_code, 200, response.text)
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(len(seen), 1)
        for flag in ("disable_abnormal_invoice_detection", "portauth_junk_flag", "skip_account_deprecation_check"):
            self.assertNotIn(flag, seen[0])
        self.assertEqual(seen[0].get("lang"), "en_US")
        self.assertEqual(len(self.verifier_calls), 1)

    def test_human_post_unaffected(self):
        self.amend(self.scenario)
        bill = self.scenario.bill
        response = self.call("human", "account.move", "action_post", {"ids": [bill.id]})
        self.assertEqual(response.status_code, 200, response.text)
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(self.verifier_calls, [])

    def test_routes_through_shared_execute_hook_when_present(self):
        self.amend(self.scenario)
        bill = self.scenario.bill
        recorded = []

        def recorder(env, **kwargs):
            recorded.append(kwargs)
            return kwargs["action"]()

        with patch.object(guard, "execute_authorized", recorder, create=True):
            response = self.post([bill.id])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0]["operation"], "vendor_bill:post")
        self.assertEqual(recorded[0]["resource"], f"/vendor-bills/{bill.id}")
        self.assertEqual(recorded[0]["fingerprint_data"], {"billId": str(bill.id)})
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")

    def test_nested_post_inside_authorized_mutation_is_not_reguarded(self):
        # Odoo posts a payment's own journal entry through account.move.action_post
        # while the guarded payment runs; that inner post is part of the verified action.
        from odoo.addons.portauth_odoo import finance_guard

        self.amend(self.scenario)
        bill = self.scenario.bill
        ap = self.env["res.users"].search([("login", "=", "portauth-ap")])
        with self.assertRaisesRegex(AccessError, "ingress_missing"):
            bill.with_user(ap).action_post()
        with finance_guard.authorized_mutation():
            self.assertTrue(finance_guard.in_authorized_mutation())
            bill.with_user(ap).action_post()
        self.assertFalse(finance_guard.in_authorized_mutation())
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(self.verifier_calls, [])

    def test_confirmation_route_refused_for_agent(self):
        bill = self.scenario.bill
        response = self.call("ap", "account.move", "action_validate_moves_with_confirmation", {"ids": [bill.id]},
                             "confirm-route", chain=self.chain(self.scenario, leaf="d2"))
        self.assert_denied(response, "unsupported_post_route")
        self.assertEqual(self.verifier_calls, [])
        self.assert_draft(bill)

    def test_validate_wizard_route_refused_for_agent(self):
        bill = self.scenario.bill
        chain = self.chain(self.scenario, leaf="d2")
        created = self.call("ap", "validate.account.move", "create",
                            {"vals_list": [{"move_ids": [Command.set(bill.ids)]}]}, "wizard-route:create", chain=chain)
        if created.status_code == 200:
            ids = created.json()
            response = self.call("ap", "validate.account.move", "validate_move",
                                 {"ids": ids if isinstance(ids, list) else [ids]}, "wizard-route", chain=chain)
            self.assert_denied(response, "unsupported_post_route")
        else:
            # A later guard may refuse the wizard itself; the bill must still stay draft.
            self.assertEqual(created.status_code, 403, created.text)
        self.assertEqual(self.verifier_calls, [])
        self.assert_draft(bill)

    def test_human_confirmation_route_unaffected(self):
        bill = self.scenario.bill
        response = self.call("human", "account.move", "action_validate_moves_with_confirmation", {"ids": [bill.id]})
        self.assertEqual(response.status_code, 200, response.text)
        bill.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(self.verifier_calls, [])
