from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.addons.portauth_odoo import finance_seed, guard

from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS

VERIFIED = {"isolated_seed", "bill_guard", "payment_guard", "state_snapshot"}


@tagged("post_install", "-at_install")
class TestFinancePreflight(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Scenario = cls.env["portauth.finance.scenario"]
        cls.Scenario.ensure_canonical()

    def capabilities(self):
        return set(self.Scenario.finance_preflight()["capabilities"])

    def agent(self, role):
        return self.env["res.users"].search([("login", "=", finance_seed.AGENT_LOGINS[role])])

    def test_seeded_installation_reports_verified_capabilities(self):
        result = self.Scenario.finance_preflight()
        self.assertEqual(set(result), {"capabilities", "audience", "versions"})
        self.assertEqual(set(result["capabilities"]), VERIFIED | {"idempotent_payment"})
        self.assertEqual(result["capabilities"], sorted(result["capabilities"]))
        self.assertTrue(result["audience"])
        self.assertTrue(result["versions"]["odoo"])
        self.assertTrue(result["versions"]["portauth_odoo"])

    def test_audience_follows_the_evaluator_environment_variable(self):
        with patch.dict("os.environ", {"PORTAUTH_EVALUATOR_ID": "http://evaluator.test"}):
            self.assertEqual(self.Scenario.finance_preflight()["audience"], "http://evaluator.test")

    def test_idempotent_payment_requires_evidence_models(self):
        registry = type(self.env)
        original = registry.__contains__
        with patch.object(registry, "__contains__", lambda env, name: False if name == "portauth.receipt" else original(env, name)):
            self.assertNotIn("idempotent_payment", self.capabilities())
            self.assertEqual(self.capabilities(), VERIFIED)

    def test_idempotent_payment_needs_every_part(self):
        parts = {"portauth.decision", "portauth.attempt"}
        registry = type(self.env)
        with patch.object(guard, "execute_authorized", lambda *args, **kwargs: None, create=True), \
                patch.object(registry, "__contains__", lambda env, name: name in parts or name in env.registry):
            self.assertIn("idempotent_payment", self.capabilities())
        # Without the guard helper the models alone are not enough.
        with patch.object(guard, "execute_authorized", None):
            self.assertNotIn("idempotent_payment", self.capabilities())

    def test_broken_seed_withholds_isolated_seed(self):
        journal = self.env["account.journal"].search(
            [("code", "=", "BNK2"), ("company_id", "=", self.env.company.id)])
        journal.active = False
        self.assertNotIn("isolated_seed", self.capabilities())
        journal.active = True
        self.assertIn("isolated_seed", self.capabilities())

        self.agent("ap").portauth_agent_id = "agent:wrong"
        self.assertNotIn("isolated_seed", self.capabilities())
        self.assertLessEqual({"bill_guard", "payment_guard", "state_snapshot"}, self.capabilities())

    def test_agent_that_lost_its_role_group_withholds_isolated_seed(self):
        invoice_group = self.env.ref("account.group_account_invoice")
        self.agent("ap").group_ids = [(3, invoice_group.id)]
        self.assertNotIn("isolated_seed", self.capabilities())

    def test_archived_agent_withholds_isolated_seed(self):
        self.agent("payments").active = False
        self.assertNotIn("isolated_seed", self.capabilities())

    def test_journal_invariants_are_checked_without_repair(self):
        journal = self.env["account.journal"].search(
            [("code", "=", "BNK1"), ("company_id", "=", self.env.company.id)])
        method_line = journal.outbound_payment_method_line_ids[:1]
        self.assertTrue(method_line)
        method_line.payment_account_id = False
        self.assertNotIn("isolated_seed", self.capabilities())
        # Preflight is read-only: the missing account must not have been filled in.
        self.assertFalse(method_line.payment_account_id)

    def test_non_bank_journal_withholds_isolated_seed(self):
        journal = self.env["account.journal"].search(
            [("code", "=", "BNK1"), ("company_id", "=", self.env.company.id)])
        journal.write({"type": "cash"})
        self.assertNotIn("isolated_seed", self.capabilities())

    def test_missing_immediate_payment_term_withholds_isolated_seed(self):
        self.env["ir.model.data"].search(
            [("module", "=", "account"), ("name", "=", "account_payment_term_immediate")]).unlink()
        self.assertNotIn("isolated_seed", self.capabilities())

    def test_agents_keep_their_exact_identities(self):
        for role, agent_id in AGENTS.items():
            self.assertEqual(self.agent(role).portauth_agent_id, agent_id)

    def test_non_admin_refused(self):
        with self.assertRaises(AccessError):
            self.Scenario.with_user(self.agent("ap")).finance_preflight()
