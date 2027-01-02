from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.addons.portauth_odoo import finance_seed
from odoo.addons.portauth_odoo.models.finance_scenario import BINDING_FIELDS, STATE_FIELDS

from .finance_common import scenario_request

BASELINE_STATE = {
    "posted_bill_count": 0, "payment_count": 0, "po_unit_price": "50.00",
    "product_ref": "KEYBOARD-STANDARD", "bill_total": "5245.00", "bill_state": "draft",
    "bill_residual": "5245.00", "payment_total": "0.00",
}


@tagged("post_install", "-at_install")
class TestFinanceScenario(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Scenario = cls.env["portauth.finance.scenario"]

    def prepare(self, namespace="ns-one", **kwargs):
        return self.Scenario.prepare_scenario(scenario_request(namespace, **kwargs))

    def records(self, binding):
        env = self.env
        return (env["purchase.order"].browse(binding["po_id"]),
                env["purchase.order.line"].browse(binding["line_id"]),
                env["account.move"].browse(binding["bill_id"]))

    def pay(self, bill, amount, journal_code="BNK1"):
        journal = self.env["account.journal"].search(
            [("code", "=", journal_code), ("company_id", "=", self.env.company.id)], limit=1)
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids).create(
            {"journal_id": journal.id, "amount": amount})
        return wizard.action_create_payments()

    def test_s01_request_creates_matching_unpaid_draft_bill(self):
        binding = self.prepare()
        self.assertEqual(tuple(binding), BINDING_FIELDS)
        self.assertEqual(binding["po_ref"], "PO-ns-one")
        self.assertEqual(binding["database"], self.env.cr.dbname)
        order, line, bill = self.records(binding)
        self.assertEqual((order.name, order.state), ("PO-ns-one", "draft"))
        self.assertEqual(order.order_line, line)
        self.assertEqual(line.product_id.default_code, "KEYBOARD-STANDARD")
        self.assertEqual((line.product_qty, line.price_unit), (100, 50.0))
        self.assertEqual((bill.move_type, bill.state), ("in_invoice", "draft"))
        self.assertEqual(bill.partner_id, order.partner_id)
        self.assertEqual(bill.partner_id.ref, "V-VENDOR")
        bill_line = bill.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        self.assertEqual(len(bill_line), 1)
        self.assertEqual(bill_line.product_id.default_code, "KEYBOARD-ERGONOMIC")
        self.assertEqual((bill_line.quantity, bill_line.price_unit), (100, 52.45))
        self.assertEqual(bill_line.purchase_line_id, line)
        self.assertFalse(bill_line.tax_ids)
        self.assertEqual(bill.amount_total, 5245.0)
        self.assertEqual(bill.payment_state, "not_paid")
        self.assertEqual(binding["original_product_id"], line.product_id.id)
        self.assertEqual(binding["substitute_product_id"], bill_line.product_id.id)
        self.assertEqual(set(binding["journal_ids"]), {"BNK1", "BNK2"})

        keys = binding["api_keys"]
        self.assertEqual(set(keys), set(finance_seed.AGENT_LOGINS))
        self.assertEqual(len(set(keys.values())), 4)
        for role, key in keys.items():
            user_id = self.env["res.users.apikeys"]._check_credentials(scope="rpc", key=key)
            user = self.env["res.users"].browse(user_id)
            self.assertEqual(user.login, finance_seed.AGENT_LOGINS[role])

    def test_initial_state_is_fresh_baseline(self):
        self.prepare()
        self.assertEqual(self.Scenario.scenario_state("ns-one"), BASELINE_STATE)
        self.assertEqual(tuple(BASELINE_STATE), STATE_FIELDS)

    def test_s05_template_bill_total(self):
        self.prepare(order="ORDER-160")
        state = self.Scenario.scenario_state("ns-one")
        self.assertEqual(state["bill_total"], "8392.00")
        self.assertEqual(state["bill_residual"], "8392.00")

    def test_s02_offer_bill_total(self):
        self.prepare(offer="Q-078")
        state = self.Scenario.scenario_state("ns-one")
        self.assertEqual(state["bill_total"], "5390.00")
        self.assertEqual(state["po_unit_price"], "50.00")

    def test_namespaces_are_isolated(self):
        first, second = self.prepare("ns-one"), self.prepare("ns-two")
        for field in ("po_id", "line_id", "bill_id", "original_product_id", "substitute_product_id"):
            self.assertNotEqual(first[field], second[field], field)
        self.assertFalse(set(first["api_keys"].values()) & set(second["api_keys"].values()))
        self.assertEqual(first["journal_ids"], second["journal_ids"])
        self.assertEqual(self.Scenario.scenario_state("ns-one"), BASELINE_STATE)
        self.assertEqual(self.Scenario.scenario_state("ns-two"), BASELINE_STATE)

    def footprint(self, namespace):
        """Counts of everything a namespace could have created, read in the current transaction."""
        env = self.env
        return {
            "orders": env["purchase.order"].search_count([("name", "=", "PO-" + namespace)]),
            "scenarios": self.Scenario.search_count([("namespace", "=", namespace)]),
            "partners": env["res.partner"].search_count([("name", "like", f"[{namespace}]")]),
            "products": env["product.product"].with_context(active_test=False).search_count(
                [("name", "like", f"[{namespace}]")]),
            "bills": env["account.move"].search_count([("ref", "like", f"-{namespace}")]),
            "keys": env["res.users.apikeys"].sudo().search_count(
                [("name", "=", "PortAuth simulation " + namespace)]),
        }

    def rejected(self, request):
        """True when prepare_scenario raised ValidationError.

        Deliberately not assertRaises: that wraps the call in a savepoint and rolls
        it back, so a create made before validation would no longer be visible.
        """
        try:
            self.Scenario.prepare_scenario(request)
        except ValidationError:
            return True
        return False

    def test_existing_namespace_is_rejected_without_new_records(self):
        self.prepare()
        before = self.footprint("ns-one")
        self.assertEqual(before, {"orders": 1, "scenarios": 1, "partners": 1, "products": 2,
                                  "bills": 1, "keys": 4})
        self.assertTrue(self.rejected(scenario_request("ns-one")))
        self.assertEqual(self.footprint("ns-one"), before)

    def test_invalid_request_creates_nothing(self):
        def mutate(path, value):
            request = scenario_request("ns-bad")
            target = request
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            return request

        extra = scenario_request("ns-bad")
        extra["expectations"] = []
        cases = {
            "total": mutate(("offer", "total"), "5245.01"),
            "tax": mutate(("order", "tax_pct"), "1.00"),
            "freight": mutate(("order", "freight"), "5.00"),
            "extra key": extra,
            "currency": mutate(("offer", "currency"), "EUR"),
            "same product": mutate(("offer", "product_ref"), "KEYBOARD-STANDARD"),
            "vendor": mutate(("policy", "vendor_ref"), "V-OTHER"),
            "bill state": mutate(("bill", "state"), "posted"),
            "quantity": mutate(("offer", "quantity"), 99),
        }
        empty = dict.fromkeys(self.footprint("ns-bad"), 0)
        for label, request in cases.items():
            with self.subTest(label):
                self.assertTrue(self.rejected(request))
                self.assertEqual(self.footprint("ns-bad"), empty)
        with self.subTest("bad namespace"):
            self.assertTrue(self.rejected(scenario_request("../etc")))
            self.assertFalse(self.env["purchase.order"].search([("name", "=", "PO-../etc")]))
            self.assertFalse(self.Scenario.search([("namespace", "=", "../etc")]))

    def test_lifecycle_posts_and_pays_without_manual_steps(self):
        binding = self.prepare()
        order, _line, bill = self.records(binding)
        bill.action_post()
        self.pay(bill, 5245.0)
        self.assertEqual(self.Scenario.scenario_state("ns-one"), {
            "posted_bill_count": 1, "payment_count": 1, "po_unit_price": "50.00",
            "product_ref": "KEYBOARD-STANDARD", "bill_total": "5245.00", "bill_state": "posted",
            "bill_residual": "0.00", "payment_total": "5245.00"})
        self.assertEqual(order.state, "draft")

    def test_state_reports_actual_residual_after_partial_payment(self):
        _order, _line, bill = self.records(self.prepare())
        bill.action_post()
        self.pay(bill, 1000.0)
        state = self.Scenario.scenario_state("ns-one")
        self.assertEqual((state["bill_residual"], state["payment_count"], state["payment_total"]),
                         ("4245.00", 1, "1000.00"))

    def test_amended_line_price_formats_exactly(self):
        binding = self.prepare()
        _order, line, _bill = self.records(binding)
        line.write({"product_id": binding["substitute_product_id"], "price_unit": 52.45})
        state = self.Scenario.scenario_state("ns-one")
        self.assertEqual((state["po_unit_price"], state["product_ref"]), ("52.45", "KEYBOARD-ERGONOMIC"))

    def test_decimal_string_never_returns_negative_zero(self):
        for value in (-0.0, -0.001, "-0.00", 0.0):
            with self.subTest(value=value):
                self.assertEqual(finance_seed.decimal_string(value, 2), "0.00")
        self.assertEqual(finance_seed.decimal_string(-0.01, 2), "-0.01")

    def test_state_rejects_unmapped_product_or_cancelled_bill(self):
        binding = self.prepare("ns-one")
        _order, line, _bill = self.records(binding)
        unrelated = self.env["product.product"].create({"name": "Unrelated", "default_code": "UNRELATED"})
        line.product_id = unrelated
        with self.assertRaises(UserError):
            self.Scenario.scenario_state("ns-one")

        _order, _line, bill = self.records(self.prepare("ns-two"))
        bill.button_cancel()
        with self.assertRaises(UserError):
            self.Scenario.scenario_state("ns-two")

    def test_state_counts_extra_posted_bills_for_the_line(self):
        binding = self.prepare()
        _order, line, bill = self.records(binding)
        bill.action_post()
        extra = self.env["account.move"].create({
            "move_type": "in_invoice", "partner_id": bill.partner_id.id, "ref": "EXTRA",
            "invoice_date": fields.Date.context_today(bill),
            "invoice_line_ids": [Command.create({
                "product_id": binding["substitute_product_id"], "quantity": 1, "price_unit": 1.0,
                "tax_ids": [Command.clear()], "purchase_line_id": line.id})],
        })
        extra.action_post()
        self.assertEqual(self.Scenario.scenario_state("ns-one")["posted_bill_count"], 2)

    def test_non_admin_cannot_prepare_or_read(self):
        self.prepare()
        ap = self.env["res.users"].search([("login", "=", finance_seed.AGENT_LOGINS["ap"])])
        with self.assertRaises(AccessError):
            self.Scenario.with_user(ap).prepare_scenario(scenario_request("ns-agent"))
        with self.assertRaises(AccessError):
            self.Scenario.with_user(ap).scenario_state("ns-one")

    def test_unknown_namespace_state_is_an_error(self):
        with self.assertRaises(UserError):
            self.Scenario.scenario_state("missing")

    def test_observed_payment_requires_reconciliation_and_atomic_receipt(self):
        _order, _line, bill = self.records(self.prepare())
        with self.assertRaises(AccessError):
            self.Scenario.observed_payment("ns-one")
        bill.action_post()
        self.pay(bill, 5245.0)
        # An ordinary administrator payment has no guarded agent receipt.
        with self.assertRaisesRegex(AccessError, "atomic payment receipt"):
            self.Scenario.observed_payment("ns-one")

    def test_observed_payment_is_admin_only_and_namespace_scoped(self):
        self.prepare()
        ap = self.env["res.users"].search([("login", "=", finance_seed.AGENT_LOGINS["ap"])])
        with self.assertRaises(AccessError):
            self.Scenario.with_user(ap).observed_payment("ns-one")
        with self.assertRaises(AccessError):
            self.Scenario.observed_payment("missing")
