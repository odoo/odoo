from odoo.addons.portauth_odoo import guard
from odoo.addons.portauth_odoo.policy_map import POLICY_MAP

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult

from .common import IngressCase
from .finance_common import FinanceCase

ROWS = {row["method"]: row for row in POLICY_MAP}


class TestPolicyMapRows(IngressCase):
    def test_map_has_three_complete_rows(self):
        self.assertEqual(len(POLICY_MAP), 3)
        for row in POLICY_MAP:
            self.assertTrue(all(row.values()), row)
        self.assertEqual(len({row["method"] for row in POLICY_MAP}), 3)
        self.assertEqual(len({row["operation"] for row in POLICY_MAP}), 3)

    def test_po_line_write_sends_exactly_mapped_fields(self):
        row = ROWS["purchase.order.line.write"]
        seen = []

        def verifier(**kwargs):
            seen.append(kwargs)
            return AuthorizationResult(True, "audit-allow")

        self.patch(guard, "authorize", verifier)
        response = self.call(self.agent_key, "purchase.order.line", "write",
                             {"ids": [self.line.id], "vals": {"price_unit": 52.45}},
                             chain=self.valid_chain(), key="map-po")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(seen), 1)
        self.assertEqual(set(seen[0]["context"]), set(row["context_fields"]))
        self.assertEqual(seen[0]["operation"], row["operation"])


class TestPolicyMapFinance(FinanceCase):
    def setUp(self):
        super().setUp()
        self.patch(guard, "authorize", self.engine_double)

    def test_bill_post_sends_exactly_mapped_fields(self):
        row = ROWS["account.move.action_post"]
        self.amend(self.scenario)
        response = self.call("ap", "account.move", "action_post", {"ids": [self.scenario.bill.id]},
                             "map-bill", chain=self.chain(self.scenario, leaf="d2"))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(self.verifier_calls), 1)
        sent = self.verifier_calls[0]
        self.assertEqual(set(sent["context"]), set(row["context_fields"]))
        self.assertEqual(sent["operation"], row["operation"])

    def test_payment_register_sends_exactly_mapped_fields(self):
        row = ROWS["account.payment.register.action_create_payments"]
        self.amend(self.scenario)
        bill = self.scenario.bill
        bill.action_post()
        active = {"active_model": "account.move", "active_ids": [bill.id], "active_id": bill.id}
        created = self.call("payments", "account.payment.register", "create", {
            "vals_list": [{"journal_id": self.scenario.binding["journal_ids"]["BNK1"], "amount": 5245.0}],
            "context": active,
        }, "map-wizard", chain=self.chain(self.scenario))
        self.assertEqual(created.status_code, 200, created.text)
        response = self.call("payments", "account.payment.register", "action_create_payments", {
            "ids": created.json(), "context": {"active_model": "account.move", "active_ids": [bill.id]},
        }, "map-pay", chain=self.chain(self.scenario))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(self.verifier_calls), 1)
        sent = self.verifier_calls[0]
        self.assertEqual(set(sent["context"]), set(row["context_fields"]))
        self.assertEqual(sent["operation"], row["operation"])
