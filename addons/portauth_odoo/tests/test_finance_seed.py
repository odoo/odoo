from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.addons.portauth_odoo import finance_seed

from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS


@tagged("post_install", "-at_install")
class TestFinanceSeed(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Scenario = cls.env["portauth.finance.scenario"]

    def agents(self):
        return {role: self.env["res.users"].search([("login", "=", login)])
                for role, login in finance_seed.AGENT_LOGINS.items()}

    def test_canonical_seed_creates_w14_inventory(self):
        result = self.Scenario.ensure_canonical()
        vendor = self.env["res.partner"].browse(result["vendor_id"])
        self.assertEqual(vendor.ref, "V-VENDOR")
        # Scenario namespaces share the vendor reference; only the canonical vendor may carry it otherwise.
        scenario_vendors = self.Scenario.search([]).po_id.partner_id
        self.assertEqual(self.env["res.partner"].search_count(
            [("ref", "=", "V-VENDOR"), ("id", "not in", scenario_vendors.ids)]), 1)

        self.assertEqual(set(result["product_ids"]), {"KEYBOARD-STANDARD", "KEYBOARD-ERGONOMIC"})
        for product in self.env["product.product"].browse(result["product_ids"].values()):
            values = product.product_template_attribute_value_ids
            self.assertEqual(len(values), 5)
            for value in values:
                self.assertTrue(value.attribute_id.name.startswith("PortAuth "), value.attribute_id.name)

        order = self.env["purchase.order"].browse(result["po_id"])
        self.assertEqual((order.name, order.state), ("PO-1001", "draft"))
        self.assertEqual(order.order_line.ids, [result["line_id"]])

        bill = self.env["account.move"].browse(result["bill_id"])
        self.assertEqual((bill.move_type, bill.state, bill.payment_state), ("in_invoice", "draft", "not_paid"))
        self.assertEqual(bill.partner_id, vendor)
        product_lines = bill.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        self.assertEqual(product_lines.purchase_line_id.id, result["line_id"])
        self.assertEqual(len(product_lines), 1)
        self.assertFalse(product_lines.tax_ids)

        self.assertEqual(set(result["journal_ids"]), {"BNK1", "BNK2"})
        for journal in self.env["account.journal"].browse(result["journal_ids"].values()):
            self.assertEqual(journal.type, "bank")
            self.assertTrue(all(l.payment_account_id for l in journal.outbound_payment_method_line_ids))

        group = self.env.ref("portauth_odoo.group_portauth_agent")
        for role, user in self.agents().items():
            self.assertEqual(user.id, result["agent_ids"][role])
            self.assertIn(group, user.group_ids)
            self.assertEqual(user.portauth_agent_id, AGENTS[role])

    def test_canonical_seed_is_rerunnable(self):
        first = self.Scenario.ensure_canonical()

        def counts():
            return (
                self.env["account.journal"].search_count([("code", "in", ["BNK1", "BNK2"]), ("company_id", "=", self.env.company.id)]),
                self.env["res.users"].search_count([("login", "in", list(finance_seed.AGENT_LOGINS.values()))]),
                self.env["account.move"].search_count([("ref", "=", "BR-INV-CANONICAL")]),
            )
        before = counts()
        self.assertEqual(before, (2, 4, 1))
        self.assertEqual(self.Scenario.ensure_canonical(), first)
        self.assertEqual(counts(), before)

    def test_existing_canonical_bill_is_left_untouched(self):
        result = self.Scenario.ensure_canonical()
        bill = self.env["account.move"].browse(result["bill_id"])
        bill.invoice_line_ids.price_unit = 52.45
        self.assertEqual(self.Scenario.ensure_canonical()["bill_id"], bill.id)
        self.assertAlmostEqual(bill.invoice_line_ids.price_unit, 52.45)

    def test_agent_rights_are_role_scoped(self):
        self.Scenario.ensure_canonical()
        users = self.agents()
        purchase = "purchase.group_purchase_user"
        invoice = "account.group_account_invoice"
        # Coordinator can read the purchase candidate for its root-level
        # authorization preview; protected writes remain PortAuth-gated.
        self.assertTrue(users["coordinator"].has_group(purchase))
        self.assertFalse(users["coordinator"].has_group(invoice))
        self.assertTrue(users["procurement"].has_group(purchase))
        self.assertFalse(users["procurement"].has_group(invoice))
        self.assertTrue(users["ap"].has_group(invoice))
        self.assertTrue(users["payments"].has_group(invoice))
        for user in users.values():
            self.assertFalse(user.has_group("base.group_system"))

    def test_rerun_resets_drifted_agent_groups(self):
        self.Scenario.ensure_canonical()
        coordinator = self.agents()["coordinator"]
        coordinator.group_ids = [(4, self.env.ref("base.group_system").id)]
        self.Scenario.ensure_canonical()
        self.assertFalse(coordinator.has_group("base.group_system"))

    def test_rotated_keys_are_distinct_and_authenticate(self):
        self.Scenario.ensure_canonical()
        users = self.agents()
        keys = finance_seed.rotate_keys(self.env, users, "PortAuth test rotation")
        self.assertEqual(len(set(keys.values())), 4)
        for role, key in keys.items():
            self.assertEqual(self.env["res.users.apikeys"]._check_credentials(scope="rpc", key=key), users[role].id)
        rotated = finance_seed.rotate_keys(self.env, users, "PortAuth test rotation")
        self.assertFalse(set(rotated.values()) & set(keys.values()))
        for key in keys.values():
            self.assertIsNone(self.env["res.users.apikeys"]._check_credentials(scope="rpc", key=key))

    def test_non_admin_cannot_seed(self):
        self.Scenario.ensure_canonical()
        with self.assertRaises(AccessError):
            self.Scenario.with_user(self.agents()["ap"]).ensure_canonical()

    def test_journal_must_be_a_company_currency_bank_journal(self):
        with self.assertRaises(UserError):
            finance_seed.ensure_journal(self.env, "BILL", "Not a bank")
        other = self.env["res.currency"].with_context(active_test=False).search(
            [("id", "!=", self.env.company.currency_id.id)], limit=1)
        journal = finance_seed.ensure_journal(self.env, "BNKX", "Foreign bank")
        journal.currency_id = other
        self.assertTrue(other)
        with self.assertRaises(UserError):
            finance_seed.ensure_journal(self.env, "BNKX", "Foreign bank")

    def test_missing_outstanding_account_falls_back_to_paop1(self):
        chart_xmlid = self.env["ir.model.data"].search([
            ("module", "=", "account"), ("name", "like", "%account_journal_payment_credit_account_id")])
        chart_xmlid.unlink()
        journal = finance_seed.ensure_journal(self.env, "BNKY", "Fallback bank")
        accounts = journal.outbound_payment_method_line_ids.payment_account_id
        self.assertEqual(accounts.code, "PAOP1")
        self.assertEqual(accounts.account_type, "asset_current")
        self.assertTrue(accounts.reconcile)
        self.assertEqual(finance_seed.ensure_journal(self.env, "BNKZ", "Again bank")
                         .outbound_payment_method_line_ids.payment_account_id, accounts)
