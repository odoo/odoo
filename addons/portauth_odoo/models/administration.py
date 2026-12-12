"""Human credential administration and immutable lifecycle audit records."""

import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import timezone
from urllib.parse import urlsplit

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.addons.portauth_odoo.portauth_chain.credential_admin import (
    CredentialAdminError, introspect_credential, issue_credential, revoke_credential,
)
from odoo.addons.portauth_odoo.portauth_chain.json_display import pretty_json

PERMISSION = re.compile(r"^[A-Za-z0-9_]+:[A-Za-z0-9_]+$")


def _issuer_config():
    return (os.environ.get("PORTAUTH_ISSUER_URL", "http://portauth-issuer:3100"),
            os.environ.get("PORTAUTH_ISSUER_KEY", ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PortAuthAdminEvent(models.Model):
    _name = "portauth.admin.event"
    _description = "PortAuth administrative audit event"
    _order = "create_date desc, id desc"

    action = fields.Selection([
        ("issue", "Credential issued"), ("revoke", "Credential revoked"),
        ("refresh", "Credential status checked"), ("agent_run", "Agent run started"),
        ("approve", "Business request approved"),
        ("reject", "Business request rejected"),
    ], required=True, readonly=True, index=True)
    actor_id = fields.Many2one("res.users", required=True, readonly=True, ondelete="restrict")
    credential_id = fields.Char(readonly=True, index=True)
    approval_id = fields.Many2one("portauth.business.approval", readonly=True, ondelete="restrict")
    detail = fields.Text(readonly=True)
    agent_run_id = fields.Char(readonly=True, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get("portauth_internal_audit"):
            raise AccessError("PortAuth audit events are written only by lifecycle actions.")
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError("PortAuth administrative audit events are immutable.")

    def unlink(self):
        raise AccessError("PortAuth administrative audit events are retained.")


class PortAuthCredential(models.Model):
    _name = "portauth.credential"
    _description = "Human-administered PortAuth credential grant"
    _order = "create_date desc, id desc"

    PURPOSE_PERMISSIONS = {
        "procurement_coordination": "purchase_order:write_line\nvendor_order:submit",
        "keyboard_replenishment": "purchase_order:write_line\nvendor_order:submit",
        "accounts_payable": "vendor_bill:post\nvendor_payment:register\nvendor_remittance:send",
        "payments": "vendor_payment:register\nvendor_remittance:send",
    }
    REPLENISHMENT_AUDIENCE = "http://portauth-engine:3200|http://brenner-engine:3200"

    name = fields.Char(
        string="Credential name", required=True,
        help="A recognizable business label, such as Procurement agent UAT grant.")
    purpose = fields.Selection([
        ("keyboard_replenishment", "Replenish keyboard stock (Caldwell and Brenner)"),
        ("procurement_coordination", "Procurement coordinator — update and submit orders"),
        ("accounts_payable", "Accounts payable agent — post bills and make payments"),
        ("payments", "Payments agent — register payments and send remittances"),
        ("custom", "Advanced — define custom authority"),
    ], string="Business purpose", required=True, default="custom",
       help="Choose the closest business job. PortAuth fills in its technical permissions.")
    agent_goal = fields.Char(
        string="Agent goal", default="Keep Caldwell keyboard stock replenished.",
        help="The business outcome the running procurement agent should pursue.")
    agent_id = fields.Char(
        string="Credential subject (agent ID)", required=True, index=True,
        default="agent:buyer-procurement",
        help="For keyboard replenishment this is the configured Caldwell procurement agent identity.")
    audience = fields.Selection([
        ("http://portauth-engine:3200", "Caldwell PortAuth"),
        ("http://brenner-engine:3200", "Brenner PortAuth"),
        (REPLENISHMENT_AUDIENCE, "Caldwell and Brenner — keyboard replenishment"),
    ], string="Receiving system", required=True, default=REPLENISHMENT_AUDIENCE,
       help="Only this system is intended to accept the credential.")
    vendor_ref = fields.Selection([
        ("V-VENDOR", "Brenner"),
        ("V-OTHER", "Other vendor (wrong-vendor UAT case)"),
    ], string="Allowed vendor", default="V-VENDOR")
    maximum_amount = fields.Float(
        string="Maximum per order (USD)", default=6000.0,
        help="No single replenishment order authorized by this credential may exceed this amount.")
    cumulative_amount = fields.Float(
        string="Maximum across this credential (USD)", default=12000.0,
        help="All replenishment orders combined over this credential's lifetime may not exceed this amount.")
    permissions_text = fields.Text(
        string="Technical permissions", required=True,
        default="purchase_order:write_line\nvendor_order:submit",
        help="One operation permission per line, for example purchase_order:write_line.")
    restriction_mode = fields.Selection([
        ("none", "Use the limits above only"),
        ("advanced", "Add advanced JSON restrictions"),
    ], string="Restrictions", required=True, default="advanced",
       help="The replenishment grant always includes its vendor and order-total limits. This controls only extra constraints.")
    constraints_json = fields.Text(
        string="Advanced constraints (JSON)", required=True, default="[]",
        help="A JSON array of typed PortAuth constraints. The issuer validates the final request.")
    valid_until = fields.Datetime(required=True)
    state = fields.Selection([
        ("draft", "Draft"), ("active", "Active"), ("expired", "Expired"),
        ("revoked", "Revoked"), ("error", "Needs attention"),
    ], required=True, default="draft", readonly=True, index=True)
    credential_id = fields.Char(readonly=True, copy=False, index=True)
    last_run_id = fields.Char(string="Latest agent run", readonly=True, copy=False, index=True)
    issuer_id = fields.Char(readonly=True, copy=False)
    issued_at = fields.Datetime(readonly=True, copy=False)
    revoked_at = fields.Datetime(readonly=True, copy=False)
    revoke_reason = fields.Text(copy=False)
    credential_token = fields.Text(
        string="Issued credential", readonly=True, copy=False,
        groups="portauth_odoo.group_portauth_credential_admin",
        help="Sensitive bearer credential. Share only with its intended agent wallet.")
    last_error = fields.Char(readonly=True, copy=False)
    handoff_state = fields.Selection([
        ("not_issued", "Not issued"),
        ("manual_required", "Manual handoff required"),
        ("agent_ready", "Ready to start agent"),
        ("agent_started", "Agent run started"),
        ("unavailable", "No longer usable"),
    ], string="Agent status", compute="_compute_handoff_state")
    audit_event_count = fields.Integer(
        string="Audit events", compute="_compute_audit_event_count")

    _credential_unique = models.Constraint(
        "UNIQUE(credential_id)", "An issued credential may be recorded only once.")

    @api.onchange("purpose")
    def _onchange_purpose(self):
        self.agent_id = False
        self.audience = False
        self.permissions_text = False
        self.restriction_mode = False
        self.constraints_json = False
        permissions = self.PURPOSE_PERMISSIONS.get(self.purpose)
        if permissions:
            self.permissions_text = permissions
            self.restriction_mode = "none"
            self.constraints_json = "[]"
            if self.purpose == "keyboard_replenishment":
                self.audience = self.REPLENISHMENT_AUDIENCE
                self.agent_id = "agent:buyer-procurement"
            else:
                self.audience = "http://portauth-engine:3200"

    @api.onchange("restriction_mode")
    def _onchange_restriction_mode(self):
        if self.restriction_mode == "none":
            self.constraints_json = "[]"

    @api.constrains("purpose", "maximum_amount", "cumulative_amount")
    def _check_replenishment_limits(self):
        for record in self.filtered(lambda item: item.purpose == "keyboard_replenishment"):
            per_order = record.maximum_amount
            cumulative = record.cumulative_amount
            if (not math.isfinite(per_order) or per_order <= 0
                    or not math.isfinite(cumulative) or cumulative <= 0):
                raise ValidationError("Enter positive amounts for both replenishment spending limits.")
            if cumulative < per_order:
                raise ValidationError("Maximum across this credential must be at least the maximum per order.")

    def _require_admin(self):
        if not (self.env.is_admin() or self.env.user.has_group("portauth_odoo.group_portauth_credential_admin")):
            raise AccessError("Credential lifecycle actions require the PortAuth credential administrator role.")

    def _compute_audit_event_count(self):
        events = self.env["portauth.admin.event"]
        for record in self:
            record.audit_event_count = (
                events.search_count([("credential_id", "=", record.credential_id)])
                if record.credential_id else 0
            )

    def _compute_handoff_state(self):
        for record in self:
            if record.state == "active" and record.credential_id:
                if record.purpose == "keyboard_replenishment":
                    record.handoff_state = "agent_started" if record.last_run_id else "agent_ready"
                else:
                    record.handoff_state = "manual_required"
            elif record.state in {"expired", "revoked"}:
                record.handoff_state = "unavailable"
            else:
                record.handoff_state = "not_issued"

    def action_view_audit(self):
        self.ensure_one()
        self._require_admin()
        if not self.credential_id:
            raise UserError("Issue the credential before viewing its audit history.")
        return {
            "type": "ir.actions.act_window",
            "name": "Credential audit history",
            "res_model": "portauth.admin.event",
            "view_mode": "list",
            "domain": [("credential_id", "=", self.credential_id)],
            "context": {"create": False},
        }

    def _audit(self, action, detail="", agent_run_id=False):
        self.ensure_one()
        self.env["portauth.admin.event"].sudo().with_context(portauth_internal_audit=True).create({
            "action": action, "actor_id": self.env.user.id,
            "credential_id": self.credential_id or False, "agent_run_id": agent_run_id or False,
            "detail": detail,
        })

    def _request_values(self):
        self.ensure_one()
        permissions_text = self.PURPOSE_PERMISSIONS.get(self.purpose, self.permissions_text or "")
        permissions = [item.strip() for item in permissions_text.splitlines() if item.strip()]
        if not permissions or len(permissions) != len(set(permissions)) or any(not PERMISSION.fullmatch(p) for p in permissions):
            raise ValidationError("Permissions must be unique operation names, one per line.")
        try:
            extra_constraints = json.loads("[]" if self.restriction_mode == "none" else self.constraints_json or "")
        except (ValueError, TypeError):
            raise ValidationError("Constraints must be a JSON array.") from None
        constraints = extra_constraints
        if self.purpose == "keyboard_replenishment":
            if not self.vendor_ref:
                raise ValidationError("Choose an allowed vendor.")
            self._check_replenishment_limits()
            constraints = [
                {"type": "EnumeratedListConstraint", "field": "vendorRef", "allowed": [self.vendor_ref]},
                {"type": "NumericLimitConstraint", "field": "amount", "operator": "lte",
                 "value": self.maximum_amount, "currency": "USD"},
                {"id": "replenishment-total", "type": "CumulativeLimitConstraint",
                 "field": "committedAmount", "maxAmount": self.cumulative_amount,
                 "period": "forever", "scope": "credential"},
                *extra_constraints,
            ]
        if not isinstance(constraints, list) or any(not isinstance(item, dict) for item in constraints):
            raise ValidationError("Constraints must be a JSON array of objects.")
        expiry = fields.Datetime.to_datetime(self.valid_until)
        if not expiry or expiry <= fields.Datetime.now():
            raise ValidationError("Credential expiry must be in the future.")
        return permissions, constraints, expiry.replace(tzinfo=timezone.utc)

    def action_issue(self):
        self.ensure_one()
        self._require_admin()
        if self.state != "draft" or self.credential_id:
            raise UserError("Only a draft grant can be issued.")
        permissions, constraints, expiry = self._request_values()
        issuer_url, issuer_key = _issuer_config()
        audience = self.audience.split("|") if "|" in self.audience else self.audience
        try:
            result = issue_credential(
                issuer_url, issuer_key, agent_id=self.agent_id, audience=audience,
                permissions=permissions, constraints=constraints, valid_until=expiry)
        except CredentialAdminError as exc:
            self.write({"state": "error", "last_error": str(exc)})
            raise UserError(str(exc)) from None
        self.write({
            "state": "active", "credential_id": result["credentialId"],
            "credential_token": result["credential"], "issuer_id": result["issuerId"],
            "issued_at": fields.Datetime.now(), "last_error": False,
        })
        self._audit(
            "issue",
            "Issued for subject %s and audience %s; token stored in Odoo, manual agent handoff required."
            % (self.agent_id, ", ".join(audience) if isinstance(audience, list) else audience),
        )
        return True

    def action_start_agent(self):
        self.ensure_one()
        self._require_admin()
        if self.purpose != "keyboard_replenishment" or self.state != "active" or not self.credential_token:
            raise UserError("Issue an active keyboard-replenishment grant before starting its agent.")
        self.action_refresh_status()
        if self.state != "active":
            raise UserError("This grant is expired or revoked. The agent was not started.")
        runtime_url = os.environ.get("PORTAUTH_AGENT_RUNTIME_URL", "")
        runtime_key = os.environ.get("PORTAUTH_AGENT_RUNTIME_KEY", "")
        public_url = os.environ.get("PORTAUTH_AGENT_RUNTIME_PUBLIC_URL", "")
        parsed = urlsplit(runtime_url)
        public = urlsplit(public_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password
                or parsed.query or parsed.fragment or not runtime_key or len(runtime_key) < 32
                or public.scheme != "https" or not public.netloc or public.path or public.query or public.fragment):
            raise UserError("The hosted agent runtime is not configured for this Odoo site.")
        body = json.dumps({"credential_id": self.credential_id,
                           "credential": self.credential_token,
                           "goal": self.agent_goal or "Keep Caldwell keyboard stock replenished."}).encode("utf-8")
        request = urllib.request.Request(runtime_url, data=body, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + runtime_key,
        }, method="POST")
        try:
            with urllib.request.build_opener(_NoRedirect()).open(request, timeout=5) as response:
                status, raw = response.status, response.read(8193)
        except urllib.error.HTTPError as exc:
            status = exc.code
            try:
                raw = exc.read(8193)
            except OSError:
                raw = b""
        except (urllib.error.URLError, OSError, TimeoutError):
            raise UserError("The agent runtime is unavailable. The grant remains active; no run was confirmed.") from None
        if len(raw) > 8192:
            raise UserError("The agent runtime returned an invalid response. Check run status before retrying.")
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            raise UserError("The agent runtime returned an invalid response. Check run status before retrying.") from None
        run_id = result.get("run_id") if isinstance(result, dict) else None
        if (status != 202 or not isinstance(result, dict)
                or result.get("accepted") is not True or not isinstance(run_id, str)):
            if status == 409:
                raise UserError("An agent run is already in progress. Open the guided demo to follow it.")
            raise UserError("The agent runtime did not accept this run. Check its status before retrying.")
        self.write({"last_run_id": run_id})
        self._audit("agent_run", "Started the keyboard replenishment goal.", agent_run_id=run_id)
        return {"type": "ir.actions.act_url", "url": public_url, "target": "new"}

    def action_reset_draft(self):
        self.ensure_one()
        self._require_admin()
        if self.state != "error" or self.credential_id:
            raise UserError("Only a failed, unissued grant can be returned to draft.")
        self.write({"state": "draft", "last_error": False})
        return True

    def action_revoke(self):
        self.ensure_one()
        self._require_admin()
        if self.state not in {"active", "expired"} or not self.credential_id:
            raise UserError("Only an issued credential can be revoked.")
        issuer_url, issuer_key = _issuer_config()
        try:
            revoke_credential(issuer_url, issuer_key, self.credential_id, self.revoke_reason or "Revoked in Caldwell Odoo")
        except CredentialAdminError as exc:
            self.write({"last_error": str(exc)})
            raise UserError(str(exc)) from None
        self.write({"state": "revoked", "revoked_at": fields.Datetime.now(), "last_error": False})
        self._audit("revoke", self.revoke_reason or "Revoked in Caldwell Odoo")
        return True

    def action_refresh_status(self):
        self.ensure_one()
        self._require_admin()
        if not self.credential_id:
            raise UserError("Issue the credential before checking its status.")
        issuer_url, _ = _issuer_config()
        try:
            result = introspect_credential(issuer_url, self.credential_id)
        except CredentialAdminError as exc:
            self.write({"last_error": str(exc)})
            raise UserError(str(exc)) from None
        state = "active" if result["active"] else ("revoked" if result.get("revoked") else "expired")
        self.write({"state": state, "last_error": False,
                    "revoked_at": fields.Datetime.now() if state == "revoked" and not self.revoked_at else self.revoked_at})
        self._audit("refresh", "Issuer reported state %s." % state)
        return True

    @api.model_create_multi
    def create(self, vals_list):
        self._require_admin()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get("install_mode"):
            self._require_admin()
        protected = {"agent_id", "audience", "vendor_ref", "maximum_amount", "cumulative_amount",
                     "permissions_text", "constraints_json", "valid_until"}
        if protected & set(vals) and any(record.state != "draft" for record in self):
            raise AccessError("Issued credential scope is immutable; revoke it and create a new grant.")
        return super().write(vals)

    def unlink(self):
        if any(record.state != "draft" for record in self):
            raise AccessError("Issued credential records are retained for audit.")
        self._require_admin()
        return super().unlink()


class PortAuthBusinessApproval(models.Model):
    _name = "portauth.business.approval"
    _description = "Human business decision after PortAuth verification"
    _order = "create_date desc, id desc"

    name = fields.Char(required=True)
    operation = fields.Char(required=True, readonly=True, index=True)
    resource = fields.Char(required=True, readonly=True)
    request_json = fields.Text(required=True, readonly=True)
    request_pretty_json = fields.Text(string="Formatted request details", compute="_compute_request_pretty_json")
    portauth_status = fields.Selection([
        ("permit", "Permit"), ("deny", "Deny"), ("error", "Error"),
    ], required=True, readonly=True, index=True)
    portauth_audit_id = fields.Char(readonly=True, index=True)
    state = fields.Selection([
        ("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"),
    ], required=True, default="pending", readonly=True, index=True)
    decided_by = fields.Many2one("res.users", readonly=True, ondelete="restrict")
    decided_at = fields.Datetime(readonly=True)
    reason = fields.Text()

    @api.depends("request_json")
    def _compute_request_pretty_json(self):
        for approval in self:
            approval.request_pretty_json = pretty_json(approval.request_json)

    def _require_approver(self):
        if not (self.env.is_admin() or self.env.user.has_group("portauth_odoo.group_portauth_approver")):
            raise AccessError("This action requires the PortAuth business approver role.")

    def _decide(self, state):
        self.ensure_one()
        self._require_approver()
        if self.state != "pending":
            raise UserError("This request already has a human decision.")
        if state == "approved" and self.portauth_status != "permit":
            raise AccessError("A human decision cannot override a PortAuth denial or error.")
        super(PortAuthBusinessApproval, self).write({
            "state": state, "decided_by": self.env.user.id, "decided_at": fields.Datetime.now(),
        })
        self.env["portauth.admin.event"].sudo().with_context(portauth_internal_audit=True).create({
            "action": "approve" if state == "approved" else "reject", "actor_id": self.env.user.id,
            "approval_id": self.id, "detail": self.reason or self.name,
        })
        return True

    def action_approve(self):
        return self._decide("approved")

    def action_reject(self):
        return self._decide("rejected")

    def write(self, vals):
        if set(vals) - {"reason"}:
            raise AccessError("Business approval records are changed only through approve or reject actions.")
        self._require_approver()
        return super().write(vals)

    def unlink(self):
        raise AccessError("Business approval decisions are retained for audit.")
