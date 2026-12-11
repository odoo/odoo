from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestOutbox(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(cls.env, login="mg_integration_manager",
            groups="mg_logistics_integration.group_integration_manager")
        cls.operator = new_test_user(cls.env, login="mg_integration_operator",
            groups="mg_logistics_core.group_logistics_user")
        cls.connector = cls.env["mg.integration.connector"].create({"name": "Mock carrier"})
        cls.payload = {"schema_version": 1, "event_type": "shipment.created", "data": {"reference": "S-1"}}

    def enqueue(self, key="event-1", **kwargs):
        return self.env["mg.integration.message"].with_user(self.operator).enqueue(
            self.connector.id, key, kwargs.pop("payload", self.payload), **kwargs)

    def test_idempotent_replay_and_conflict(self):
        first = self.enqueue()
        self.assertEqual(first, self.enqueue())
        changed = dict(self.payload, data={"reference": "S-2"})
        with self.assertRaises(ValidationError):
            self.enqueue(payload=changed)
        message = self.env["mg.integration.message"].browse(first)
        with self.assertRaises(AccessError):
            message.with_user(self.operator).write({"state": "done"})
        with self.assertRaises(AccessError):
            message.with_user(self.manager).write({"payload": self.payload})
        with self.assertRaises(AccessError):
            message.with_user(self.manager).unlink()

    def test_worker_authorization_and_single_delivery(self):
        message = self.env["mg.integration.message"].browse(self.enqueue())
        with self.assertRaises(AccessError):
            message.with_user(self.operator).action_process()
        message.with_user(self.manager).action_process()
        self.assertEqual(message.state, "done")
        self.assertTrue(message.receipt.startswith("MOCK:"))
        message.with_user(self.manager).action_process()
        self.assertEqual(message.attempts, 1)
        self.assertEqual(len(message.attempt_ids), 1)
        with self.assertRaises(AccessError):
            message.attempt_ids.with_user(self.manager).write({"success": False})

    def test_retry_dead_letter_and_manual_recovery(self):
        self.connector.write({"mock_failures": 2, "max_attempts": 1})
        message = self.env["mg.integration.message"].browse(self.enqueue())
        message.with_user(self.manager).action_process()
        self.assertEqual(message.state, "dead")
        self.assertEqual(message.attempts, 1)
        self.connector.mock_failures = 0
        message.with_user(self.manager).action_retry()
        message.with_user(self.manager).action_process()
        self.assertEqual(message.state, "done")
        self.assertEqual(message.attempts, 2)
        self.assertEqual(len(message.attempt_ids), 2)

    def test_schema_and_forged_status_rejected(self):
        for payload in ([], {"schema_version": 2, "event_type": "x", "data": {}},
                        dict(self.payload, data={"cost": float("nan")})):
            with self.assertRaises(ValidationError):
                self.enqueue(payload=payload)
        with self.assertRaises(AccessError):
            self.env["mg.integration.message"].with_user(self.operator).create({
                "connector_id": self.connector.id, "idempotency_key": "forged",
                "payload": self.payload, "state": "done"})

    def test_context_cannot_forge_worker_values(self):
        message = self.env["mg.integration.message"].with_user(self.operator).with_context(
            default_state="done", default_attempts=99, default_receipt="FAKE").create({
                "connector_id": self.connector.id, "idempotency_key": "context-forgery",
                "payload": self.payload})
        self.assertEqual(message.state, "pending")
        self.assertEqual(message.attempts, 0)
        self.assertFalse(message.receipt)

    def test_company_isolation(self):
        other = self.env["res.company"].create({"name": "Integration isolated company"})
        connector = self.env["mg.integration.connector"].with_company(other).create({
            "name": "Other connector", "company_id": other.id})
        with self.assertRaises(AccessError):
            self.env["mg.integration.message"].with_user(self.operator).enqueue(
                connector.id, "cross-company", self.payload)
        visible = self.env["mg.integration.connector"].with_user(self.operator).search([])
        self.assertNotIn(connector, visible)

    def test_enqueue_rolls_back_with_business_transaction(self):
        # No independent commit occurs in enqueue or mock delivery.
        try:
            with self.env.cr.savepoint():
                message_id = self.enqueue(key="rollback-test")
                message = self.env["mg.integration.message"].browse(message_id)
                message.with_user(self.manager).action_process()
                raise RuntimeError("Rollback associated business operation")
        except RuntimeError:
            pass
        self.assertFalse(self.env["mg.integration.message"].search([
            ("idempotency_key", "=", "rollback-test")]))
