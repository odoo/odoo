from datetime import timedelta
import json
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPortAuthAdministration(TransactionCase):
    def grant(self):
        return self.env["portauth.credential"].create({
            "name": "Keyboard purchasing authority", "agent_id": "agent:buyer-coordinator",
            "audience": "http://portauth-engine:3200",
            "permissions_text": "purchase_order:write_line\nvendor_order:submit",
            "constraints_json": "[]", "valid_until": fields.Datetime.now() + timedelta(hours=1),
        })

    def test_admin_issues_refreshes_and_revokes_with_immutable_audit(self):
        grant = self.grant()
        issued = {"credentialId": "urn:uuid:admin-test", "credential": "header.payload.signature",
                  "issuerId": "http://portauth-issuer:3100", "validFrom": "2026-11-03T00:00:00Z",
                  "validUntil": "2026-11-04T00:00:00Z"}
        with patch("odoo.addons.portauth_odoo.models.administration.issue_credential", return_value=issued):
            grant.action_issue()
        self.assertEqual((grant.state, grant.credential_id), ("active", "urn:uuid:admin-test"))
        self.assertEqual(grant.handoff_state, "manual_required")
        self.assertEqual(self.env["portauth.admin.event"].search([("credential_id", "=", grant.credential_id)]).action, "issue")
        with self.assertRaises(AccessError):
            grant.write({"permissions_text": "vendor_payment:register"})
        with patch("odoo.addons.portauth_odoo.models.administration.revoke_credential", return_value={"revoked": True}):
            grant.revoke_reason = "Assignment ended"
            grant.action_revoke()
        self.assertEqual(grant.state, "revoked")
        self.assertEqual(grant.handoff_state, "unavailable")
        self.assertEqual(self.env["portauth.admin.event"].search_count([("credential_id", "=", grant.credential_id)]), 2)
        with self.assertRaises(AccessError):
            self.env["portauth.admin.event"].search([], limit=1).unlink()

    def test_guided_business_purpose_generates_technical_authority(self):
        grant = self.env["portauth.credential"].create({
            "name": "Guided procurement grant",
            "purpose": "procurement_coordination",
            "agent_id": "agent:guided-procurement",
            "audience": "http://portauth-engine:3200",
            "permissions_text": "ignored:for_preset",
            "restriction_mode": "none",
            "constraints_json": "not used for an unrestricted preset",
            "valid_until": fields.Datetime.now() + timedelta(hours=1),
        })
        issued = {
            "credentialId": "urn:uuid:guided-test", "credential": "header.payload.signature",
            "issuerId": "http://portauth-issuer:3100", "validFrom": "2026-11-03T00:00:00Z",
            "validUntil": "2026-11-04T00:00:00Z",
        }
        with patch(
            "odoo.addons.portauth_odoo.models.administration.issue_credential",
            return_value=issued,
        ) as issue:
            grant.action_issue()
        self.assertEqual(
            issue.call_args.kwargs["permissions"],
            ["purchase_order:write_line", "vendor_order:submit"],
        )
        self.assertEqual(issue.call_args.kwargs["constraints"], [])

    def test_keyboard_grant_uses_brenner_limit_and_both_receivers(self):
        grant = self.env["portauth.credential"].create({
            "name": "Keyboard replenishment UAT", "purpose": "keyboard_replenishment",
            "agent_goal": "Keep Caldwell keyboard stock replenished.",
            "maximum_amount": 6000, "cumulative_amount": 12000, "restriction_mode": "none",
            "valid_until": fields.Datetime.now() + timedelta(days=2),
        })
        issued = {
            "credentialId": "urn:uuid:12345678-1234-4234-8234-123456789abc",
            "credential": "header.payload.signature", "issuerId": "http://portauth-issuer:3100",
            "validFrom": "2026-11-03T00:00:00Z", "validUntil": "2026-11-05T00:00:00Z",
        }
        with patch("odoo.addons.portauth_odoo.models.administration.issue_credential", return_value=issued) as issue:
            grant.action_issue()
        self.assertEqual(issue.call_args.kwargs["agent_id"], "agent:buyer-procurement")
        self.assertEqual(issue.call_args.kwargs["audience"], [
            "http://portauth-engine:3200", "http://brenner-engine:3200"])
        self.assertEqual(issue.call_args.kwargs["constraints"], [
            {"type": "EnumeratedListConstraint", "field": "vendorRef", "allowed": ["V-VENDOR"]},
            {"type": "NumericLimitConstraint", "field": "amount", "operator": "lte",
             "value": 6000.0, "currency": "USD"},
            {"id": "replenishment-total", "type": "CumulativeLimitConstraint",
             "field": "committedAmount", "maxAmount": 12000.0,
             "period": "forever", "scope": "credential"},
        ])
        self.assertEqual(grant.handoff_state, "agent_ready")

    def test_keyboard_cumulative_limit_cannot_be_less_than_per_order_limit(self):
        with self.assertRaisesRegex(
            ValidationError, "Maximum across this credential must be at least the maximum per order"
        ):
            self.env["portauth.credential"].create({
                "name": "Invalid keyboard limits",
                "purpose": "keyboard_replenishment",
                "maximum_amount": 6000,
                "cumulative_amount": 5000,
                "restriction_mode": "none",
                "valid_until": fields.Datetime.now() + timedelta(days=2),
            })

    def test_start_agent_passes_the_issued_token_privately_and_records_run_id(self):
        grant = self.env["portauth.credential"].create({
            "name": "Keyboard runtime UAT", "purpose": "keyboard_replenishment",
            "restriction_mode": "none", "valid_until": fields.Datetime.now() + timedelta(days=2),
        })
        issued = {
            "credentialId": "urn:uuid:12345678-1234-4234-8234-123456789abc",
            "credential": "header.payload.signature", "issuerId": "http://portauth-issuer:3100",
            "validFrom": "2026-11-03T00:00:00Z", "validUntil": "2026-11-05T00:00:00Z",
        }
        with patch("odoo.addons.portauth_odoo.models.administration.issue_credential", return_value=issued):
            grant.action_issue()

        class Response:
            status = 202
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self, _):
                return b'{"accepted":true,"run_id":"uat-agent-test-run"}'

        class Opener:
            def open(self, request, timeout):
                self.request, self.timeout = request, timeout
                return Response()

        opener = Opener()
        with patch("odoo.addons.portauth_odoo.models.administration.introspect_credential",
                   return_value={"active": True}), \
             patch("odoo.addons.portauth_odoo.models.administration.urllib.request.build_opener",
                   return_value=opener), \
             patch.dict("os.environ", {
                 "PORTAUTH_AGENT_RUNTIME_URL": "http://host.docker.internal:8765/start",
                 "PORTAUTH_AGENT_RUNTIME_KEY": "x" * 48,
                 "PORTAUTH_AGENT_RUNTIME_PUBLIC_URL": "https://demo.example.test",
             }):
            action = grant.action_start_agent()

        self.assertEqual(action["url"], "https://demo.example.test")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer " + "x" * 48)
        self.assertEqual(json.loads(opener.request.data), {
            "credential_id": issued["credentialId"], "credential": issued["credential"],
            "goal": "Keep Caldwell keyboard stock replenished.",
        })
        self.assertEqual(grant.last_run_id, "uat-agent-test-run")
        run_event = self.env["portauth.admin.event"].search([
            ("credential_id", "=", grant.credential_id), ("action", "=", "agent_run")])
        self.assertEqual(run_event.agent_run_id, "uat-agent-test-run")

    def test_human_approval_cannot_override_portauth_denial(self):
        denied = self.env["portauth.business.approval"].create({
            "name": "Rejected credential", "operation": "purchase_order:write_line",
            "resource": "/purchase-orders/PO-1/lines/1", "request_json": "{}",
            "portauth_status": "deny", "portauth_audit_id": "audit-deny",
        })
        with self.assertRaises(AccessError):
            denied.action_approve()
        denied.action_reject()
        self.assertEqual(denied.state, "rejected")

    def test_credential_admin_role_can_issue_and_records_the_real_actor(self):
        user = self.env["res.users"].create({
            "name": "Credential administrator",
            "login": "credential-role-test",
            "group_ids": [Command.set([
                self.env.ref("portauth_odoo.group_portauth_credential_admin").id,
            ])],
        })
        grant = self.env["portauth.credential"].with_user(user).create({
            "name": "Role-tested grant",
            "purpose": "procurement_coordination",
            "agent_id": "agent:role-test",
            "audience": "http://portauth-engine:3200",
            "permissions_text": "purchase_order:write_line\nvendor_order:submit",
            "restriction_mode": "none",
            "constraints_json": "[]",
            "valid_until": fields.Datetime.now() + timedelta(hours=1),
        })
        issued = {
            "credentialId": "urn:uuid:credential-role-test",
            "credential": "header.payload.signature",
            "issuerId": "http://portauth-issuer:3100",
            "validFrom": "2026-11-03T00:00:00Z",
            "validUntil": "2026-11-04T00:00:00Z",
        }
        with patch(
            "odoo.addons.portauth_odoo.models.administration.issue_credential",
            return_value=issued,
        ):
            grant.action_issue()
        event = self.env["portauth.admin.event"].search([
            ("credential_id", "=", issued["credentialId"]),
        ])
        self.assertEqual(grant.state, "active")
        self.assertEqual(event.actor_id, user)
        self.assertEqual(grant.audit_event_count, 1)
        audit_action = grant.action_view_audit()
        self.assertEqual(audit_action["res_model"], "portauth.admin.event")
        self.assertEqual(audit_action["domain"], [("credential_id", "=", issued["credentialId"])])

    def test_ordinary_user_cannot_administer_credentials_or_approvals(self):
        user = self.env["res.users"].create({"name": "Ordinary user", "login": "ordinary-admin-test"})
        with self.assertRaises(AccessError):
            self.env["portauth.credential"].with_user(user).create({
                "name": "No", "agent_id": "agent:no", "permissions_text": "x:y",
                "constraints_json": "[]", "valid_until": fields.Datetime.now() + timedelta(hours=1),
            })
        approval = self.env["portauth.business.approval"].create({
            "name": "Allowed request", "operation": "x:y", "resource": "/x",
            "request_json": "{}", "portauth_status": "permit", "portauth_audit_id": "audit-ok",
        })
        with self.assertRaises(AccessError):
            approval.with_user(user).action_approve()
