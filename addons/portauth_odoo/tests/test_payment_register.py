from unittest.mock import patch

from odoo.addons.portauth_odoo import finance_guard, finance_seed, guard

from .finance_common import FinanceCase


class TestPaymentRegister(FinanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.large = cls._scenario("t-" + cls.__name__ + "-160", order="ORDER-160")

    def setUp(self):
        super().setUp()
        self.patch(guard, "authorize", self.engine_double)

    def post_bill(self, scenario):
        """The admin posts the amended bill, standing in for AP's authorized post."""
        self.amend(scenario)
        scenario.bill.action_post()

    def create_wizard(self, bill_ids, *, scenario=None, journal="BNK1", amount=None, key="k:wizard", chain=None,
                      role="payments"):
        """Prepare the wizard exactly as LiveBackend does: role key, journal/amount and the active bill context."""
        scenario = scenario or self.scenario
        vals = {"journal_id": scenario.binding["journal_ids"][journal]}
        if amount is not None:
            vals["amount"] = amount
        response = self.call(role, "account.payment.register", "create", {
            "vals_list": [vals],
            "context": {"active_model": "account.move", "active_ids": bill_ids, "active_id": bill_ids[0]},
        }, key, chain=chain or self.chain(scenario))
        self.assertEqual(response.status_code, 200, response.text)
        ids = response.json()
        self.assertEqual(len(ids), 1)
        return ids[0]

    def pay(self, wizard_id, bill_ids, *, scenario=None, key="k", chain=None, context=None, role="payments"):
        scenario = scenario or self.scenario
        return self.call(role, "account.payment.register", "action_create_payments", {
            "ids": [wizard_id],
            "context": context or {"active_model": "account.move", "active_ids": bill_ids},
        }, key, chain=chain or self.chain(scenario))

    def state(self, scenario=None):
        self.env.invalidate_all()
        return finance_seed.scenario_state(self.env, (scenario or self.scenario).binding["namespace"])

    def wizard(self, wizard_id):
        return self.env["account.payment.register"].browse(wizard_id)

    def assert_denied(self, response, fragment):
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn(fragment, response.json()["message"])

    def assert_unpaid(self, scenario=None, residual="5245.00"):
        state = self.state(scenario)
        self.assertEqual(state["payment_count"], 0)
        self.assertEqual(state["bill_state"], "posted")
        self.assertEqual(state["bill_residual"], residual)

    def test_bnk1_full_bill_payment_succeeds(self):
        self.post_bill(self.scenario)
        bill, line = self.scenario.bill, self.scenario.line
        wizard = self.create_wizard([bill.id], amount=5245.0)
        response = self.pay(wizard, [bill.id])
        self.assertEqual(response.status_code, 200, response.text)
        state = self.state()
        self.assertEqual(state["bill_residual"], "0.00")
        self.assertEqual(state["payment_count"], 1)
        payment = bill.matched_payment_ids
        self.assertEqual(len(payment), 1)
        self.assertEqual(payment.amount, 5245.0)
        self.assertEqual(payment.journal_id.code, "BNK1")
        self.assertEqual(len(self.verifier_calls), 1)
        sent = self.verifier_calls[0]
        self.assertEqual(sent["operation"], "vendor_payment:register")
        self.assertEqual(sent["resource"], f"/vendor-bills/{bill.id}/payments")
        self.assertEqual(sent["presenter_id"], "agent:buyer-payments")
        context = dict(sent["context"])
        self.assertAlmostEqual(context.pop("priceIncreasePct"), 4.9)
        self.assertEqual(context, {
            "vendorRef": "V-VENDOR", "amount": 5245.0, "journalCode": "BNK1", "billId": str(bill.id),
            "productId": str(self.scenario.binding["substitute_product_id"]),
            "authorizationContext": {"poId": self.scenario.po.name, "lineId": str(line.id),
                                     "originalPrice": 50.0, "currency": "USD"},
        })

    def test_wrong_journal_denied(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], journal="BNK2", amount=5245.0)
        self.assert_denied(self.pay(wizard, [bill.id]), "journalCode")
        self.assert_unpaid()

    def test_over_cap_denied(self):
        self.post_bill(self.large)
        bill = self.large.bill
        wizard = self.create_wizard([bill.id], scenario=self.large, amount=8392.0)
        self.assert_denied(self.pay(wizard, [bill.id], scenario=self.large), "amount")
        self.assertEqual(len(self.verifier_calls), 1)
        self.assert_unpaid(self.large, residual="8392.00")

    def test_expired_d3_denied(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        response = self.pay(wizard, [bill.id], chain=self.chain(self.scenario, expired=True))
        self.assert_denied(response, "credential_expired")
        self.assert_unpaid()

    def test_exact_bill_enforced(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        response = self.pay(wizard, [bill.id], chain=self.chain(self.scenario, bill_id=str(self.other.bill.id)))
        self.assert_denied(response, "billId")
        self.assert_unpaid()
        self.verifier_calls.clear()
        response = self.pay(wizard, [bill.id], key="k2", chain=self.chain(self.scenario, bill_id=None))
        self.assert_denied(response, "bill_binding_missing")
        self.assertEqual(self.verifier_calls, [])
        self.assert_unpaid()

    def test_wizard_creation_alone_pays_nothing(self):
        self.post_bill(self.scenario)
        self.create_wizard([self.scenario.bill.id], amount=5245.0)
        self.assert_unpaid()
        self.assertEqual(self.verifier_calls, [])

    def test_partial_or_edited_amount_refused(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        partial = self.create_wizard([bill.id], amount=1000.0)
        self.assert_denied(self.pay(partial, [bill.id]), "partial_payment_unsupported")
        edited = self.create_wizard([bill.id], amount=5245.0, key="k2:wizard")
        response = self.call("payments", "account.payment.register", "write",
                             {"ids": [edited], "vals": {"amount": 1000.0}}, "k2:edit", chain=self.chain(self.scenario))
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_denied(self.pay(edited, [bill.id], key="k2"), "partial_payment_unsupported")
        self.assertEqual(self.verifier_calls, [])
        self.assert_unpaid()

    def test_multi_bill_wizard_refused(self):
        self.post_bill(self.scenario)
        self.post_bill(self.other)
        bills = [self.scenario.bill.id, self.other.bill.id]
        wizard = self.create_wizard(bills)
        self.assert_denied(self.pay(wizard, bills), "unsupported_payment_batch")
        self.assertEqual(self.verifier_calls, [])
        self.assert_unpaid()
        self.assert_unpaid(self.other)

    def test_bill_reset_to_draft_refused(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        bill.with_user(self.billing_user).button_draft()
        self.assert_denied(self.pay(wizard, [bill.id]), "unsupported_bill_state")
        self.assertEqual(self.verifier_calls, [])
        state = self.state()
        self.assertEqual(state["bill_state"], "draft")
        self.assertEqual(state["payment_count"], 0)

    def test_forged_rpc_context_is_ignored(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        response = self.pay(wizard, [bill.id], context={
            "active_model": "account.move", "active_ids": [self.other.bill.id], "skip_portauth": True,
            "dont_redirect_to_payments": True, "amount": 0, "journalCode": "BNK1",
        })
        self.assertEqual(response.status_code, 200, response.text)
        # Odoo would answer `true` for this flag; the agent path runs without RPC context flags.
        self.assertEqual(response.json()["res_model"], "account.payment")
        self.assertEqual(len(self.verifier_calls), 1)
        context = self.verifier_calls[0]["context"]
        self.assertEqual(context["amount"], 5245.0)
        self.assertEqual(context["billId"], str(bill.id))
        self.assertEqual(self.state()["payment_count"], 1)

    def test_fingerprint_is_stable_and_replay_derivation_does_not_raise(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        first = self.create_wizard([bill.id], amount=5245.0)
        twin = self.create_wizard([bill.id], amount=5245.0, key="k2:wizard")
        different = self.create_wizard([bill.id], amount=1000.0, key="k3:wizard")
        fingerprint = finance_guard.payment_fingerprint(self.wizard(first))
        self.assertEqual(fingerprint, finance_guard.payment_fingerprint(self.wizard(twin)))
        self.assertNotEqual(fingerprint, finance_guard.payment_fingerprint(self.wizard(different)))
        self.assertEqual(set(fingerprint), {"billId", "journalId", "journalCode", "amount", "currency",
                                            "partnerId", "paymentDate", "partnerBankId", "paymentMethodLineId"})
        self.assertEqual(fingerprint["amount"], "5245.00")
        self.assertEqual(fingerprint["billId"], str(bill.id))
        self.assertEqual(fingerprint["partnerBankId"], self.wizard(first).partner_bank_id.id or False)
        self.assertEqual(fingerprint["paymentMethodLineId"], self.wizard(first).payment_method_line_id.id)
        self.assertTrue(fingerprint["paymentMethodLineId"])

        stored = {}

        def record(env, **kwargs):
            stored.update(fingerprint=kwargs["fingerprint_data"], result=kwargs["action"]())
            return stored["result"]

        def replay(env, **kwargs):
            # A completed duplicate replays its receipt without running the action again.
            self.assertEqual(kwargs["fingerprint_data"], stored["fingerprint"])
            return stored["result"]

        with patch.object(guard, "execute_authorized", record, create=True):
            response = self.pay(first, [bill.id])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.state()["bill_residual"], "0.00")
        with patch.object(guard, "execute_authorized", replay, create=True):
            repeat = self.pay(first, [bill.id])
        self.assertEqual(repeat.status_code, 200, repeat.text)
        self.assertEqual(repeat.json(), response.json())
        self.assertEqual(self.state()["payment_count"], 1)
        self.assertEqual(len(self.verifier_calls), 1)

    def test_fingerprint_distinguishes_bank_account_and_method_line(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        base = self.wizard(self.create_wizard([bill.id], amount=5245.0))
        fingerprint = finance_guard.payment_fingerprint(base)
        banked = self.wizard(self.create_wizard([bill.id], amount=5245.0, key="k2:wizard"))
        account = self.env["res.partner.bank"].create({
            "acc_number": "PORTAUTH-FP-1", "partner_id": bill.commercial_partner_id.id})
        banked.partner_bank_id = account
        self.assertEqual(finance_guard.payment_fingerprint(banked)["partnerBankId"], account.id)
        self.assertNotEqual(finance_guard.payment_fingerprint(banked), fingerprint)
        method = self.wizard(self.create_wizard([bill.id], amount=5245.0, key="k3:wizard"))
        journal = method.journal_id
        line = self.env["account.payment.method.line"].create({
            "name": "PortAuth fingerprint", "journal_id": journal.id,
            "payment_method_id": method.payment_method_line_id.payment_method_id.id,
            "payment_account_id": method.payment_method_line_id.payment_account_id.id})
        method.payment_method_line_id = line
        self.assertEqual(finance_guard.payment_fingerprint(method)["paymentMethodLineId"], line.id)
        self.assertNotEqual(finance_guard.payment_fingerprint(method), fingerprint)

    def test_routes_through_shared_execute_hook_when_present(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        recorded = []

        def recorder(env, **kwargs):
            recorded.append(kwargs)
            return kwargs["action"]()

        with patch.object(guard, "execute_authorized", recorder, create=True):
            response = self.pay(wizard, [bill.id])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0]["operation"], "vendor_payment:register")
        self.assertEqual(recorded[0]["resource"], f"/vendor-bills/{bill.id}/payments")
        self.assertEqual(recorded[0]["fingerprint_data"], finance_guard.payment_fingerprint(self.wizard(wizard)))
        self.assertEqual(self.state()["payment_count"], 1)

    def test_human_payment_unaffected(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        context = {"active_model": "account.move", "active_ids": [bill.id], "active_id": bill.id}
        created = self.call("human", "account.payment.register", "create", {
            "vals_list": [{"journal_id": self.scenario.binding["journal_ids"]["BNK1"]}], "context": context})
        self.assertEqual(created.status_code, 200, created.text)
        response = self.call("human", "account.payment.register", "action_create_payments",
                             {"ids": created.json(), "context": context})
        self.assertEqual(response.status_code, 200, response.text)
        state = self.state()
        self.assertEqual(state["bill_residual"], "0.00")
        self.assertEqual(state["payment_count"], 1)
        self.assertEqual(self.verifier_calls, [])

    def test_real_gate_replays_payment_and_native_evidence_without_another_payment(self):
        self.post_bill(self.scenario)
        bill = self.scenario.bill
        wizard = self.create_wizard([bill.id], amount=5245.0)
        chain = self.chain(self.scenario)
        first = self.pay(wizard, [bill.id], key="native-repeat", chain=chain)
        self.assertEqual(first.status_code, 200, first.text)
        native = self.env["portauth.decision"].lookup_native("native-repeat")
        repeated = self.pay(wizard, [bill.id], key="native-repeat", chain=chain)
        self.assertEqual(repeated.status_code, 200, repeated.text)
        self.assertEqual(first.json(), repeated.json())
        self.assertEqual(self.state()["payment_count"], 1)
        self.assertEqual(len(self.verifier_calls), 1)
        self.env.invalidate_all()
        again = self.env["portauth.decision"].lookup_native("native-repeat")
        self.assertEqual(again["decision_id"], native["decision_id"])
        self.assertEqual(again["audit_record_id"], native["audit_record_id"])
        self.assertEqual(again["outcome"], "committed")
        self.assertEqual([a["outcome"] for a in again["attempts"]], ["committed", "replayed"])
        exported = self.env["portauth.decision"].scenario_evidence(
            self.scenario.binding["namespace"], [{"receiver": "Odoo", "idempotency_key": "native-repeat", "action": "pay"}])
        self.assertEqual(exported["decisions"], [again])
        self.assertEqual(exported["originals"][0]["attempts"][0]["audit_record_id"], "audit-allow")
        self.assertEqual(self.env["portauth.decision"].scenario_evidence(
            self.scenario.binding["namespace"]), {"payment_decision_count": 1})
        self.assertEqual(self.env["portauth.decision"].scenario_evidence(
            self.other.binding["namespace"], [{"receiver": "Odoo", "idempotency_key": "native-repeat", "action": "pay"}])["decisions"], [])

    def test_ap_parent_grant_cannot_execute_payments_directly(self):
        self.post_bill(self.large)
        bill = self.large.bill
        chain = self.chain(self.large, leaf="d2")
        wizard = self.create_wizard([bill.id], scenario=self.large, role="ap", chain=chain, amount=8392.0)
        self.assert_denied(self.pay(wizard, [bill.id], scenario=self.large, role="ap", chain=chain),
                           "stage_presenter_mismatch")
        self.assert_unpaid(self.large, residual="8392.00")
        self.assertEqual(self.verifier_calls, [])

    def test_agent_cannot_export_auditor_evidence(self):
        from odoo.exceptions import AccessError
        actor = self.env["res.users"].search([("login", "=", finance_seed.AGENT_LOGINS["payments"])])
        with self.assertRaises(AccessError):
            self.env["portauth.decision"].with_user(actor).scenario_evidence(self.scenario.binding["namespace"])
