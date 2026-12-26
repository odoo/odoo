import json
import os

import odoo

from odoo import api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.portauth_odoo.portauth_chain.json_display import pretty_json


class PortAuthDecision(models.Model):
    _name = "portauth.decision"
    _description = "PortAuth authorization decision"
    _order = "create_date desc, id desc"

    name = fields.Char(string="Local decision ID", required=True, readonly=True, copy=False, index=True)
    idempotency_key = fields.Char(required=True, readonly=True, copy=False, index=True)
    presenter_id = fields.Char(required=True, readonly=True, index=True)
    operation = fields.Char(required=True, readonly=True, index=True)
    resource = fields.Char(required=True, readonly=True)
    request_fingerprint = fields.Char(required=True, readonly=True)
    chain_json = fields.Text(string="Credential chain", required=True, readonly=True)
    issuers_json = fields.Text(string="Issuers", required=True, readonly=True)
    permissions_json = fields.Text(string="Permissions", required=True, readonly=True)
    context_json = fields.Text(string="Request context", required=True, readonly=True)
    verdict = fields.Selection(
        [("pending", "Pending"), ("permit", "Permit"), ("deny", "Deny"), ("error", "Error")],
        required=True, readonly=True, default="pending", index=True,
    )
    failing_constraint = fields.Char(readonly=True)
    engine_audit_id = fields.Char(string="Engine audit ID", readonly=True, index=True)
    engine_response_json = fields.Text(string="Engine response", readonly=True)
    final_outcome = fields.Selection(
        [
            ("pending", "Pending"), ("committed", "Committed"),
            ("rolled_back", "Rolled back"), ("checked", "Checked only"),
            ("denied", "Denied"), ("error", "Error"),
        ],
        required=True, readonly=True, default="pending", index=True,
    )
    business_result_json = fields.Text(string="Committed business result", readonly=True)
    context_pretty_json = fields.Text(string="Formatted request context", compute="_compute_pretty_json")
    engine_response_pretty_json = fields.Text(string="Formatted engine response", compute="_compute_pretty_json")
    business_result_pretty_json = fields.Text(string="Formatted committed result", compute="_compute_pretty_json")
    chain_pretty_json = fields.Text(string="Formatted credential chain", compute="_compute_pretty_json")
    attempt_ids = fields.One2many("portauth.attempt", "decision_id", readonly=True)
    resolution_ids = fields.One2many("portauth.controller.resolution", "refusal_id", readonly=True)
    procurement_resolution_ids = fields.One2many(
        "portauth.controller.procurement.resolution", "refusal_id", readonly=True)

    @api.depends("context_json", "engine_response_json", "business_result_json", "chain_json")
    def _compute_pretty_json(self):
        for decision in self:
            decision.context_pretty_json = pretty_json(decision.context_json)
            decision.engine_response_pretty_json = pretty_json(decision.engine_response_json)
            decision.business_result_pretty_json = pretty_json(decision.business_result_json)
            decision.chain_pretty_json = pretty_json(decision.chain_json)

    def action_begin_controller_resolution(self):
        self.ensure_one()
        if not self.env.user.has_group("portauth_odoo.group_portauth_controller"):
            raise AccessError("This workflow requires the PortAuth Controller role.")
        if self.verdict != "deny":
            raise AccessError("A Controller resolution can only start from a denied action.")
        if self.operation == "purchase_order:write_line":
            resolutions = self.env["portauth.controller.procurement.resolution"]
            existing = resolutions.search([("refusal_id", "=", self.id)], limit=1)
            if existing:
                if existing.controller_id != self.env.user:
                    raise AccessError("Another Controller already owns the follow-up for this refusal.")
            else:
                existing = resolutions.create({
                    "refusal_id": self.id, "controller_id": self.env.user.id,
                    "reason": "Human Controller follow-up after procurement authorization refusal",
                })
            return {"type": "ir.actions.act_window", "name": "Controller procurement resolution",
                    "res_model": "portauth.controller.procurement.resolution", "res_id": existing.id,
                    "view_mode": "form", "target": "current"}
        if self.operation != "vendor_payment:register":
            raise AccessError("This action type has no Controller follow-up workflow.")
        import re
        match = re.fullmatch(r"/vendor-bills/(\d+)/payments", self.resource or "")
        if not match:
            raise AccessError("The denied payment decision has no valid bill reference.")
        bill = self.env["account.move"].browse(int(match.group(1))).exists()
        if not bill or bill.move_type != "in_invoice":
            raise AccessError("The denied payment decision does not refer to a vendor bill.")
        existing = self.env["portauth.controller.resolution"].search([("refusal_id", "=", self.id)], limit=1)
        if existing:
            if existing.controller_id != self.env.user:
                raise AccessError("Another Controller already owns the follow-up for this refusal.")
            return {"type": "ir.actions.act_window", "name": "Controller resolution",
                    "res_model": "portauth.controller.resolution", "res_id": existing.id,
                    "view_mode": "form", "target": "current"}
        resolution = self.env["portauth.controller.resolution"].create({
            "refusal_id": self.id, "controller_id": self.env.user.id,
            "bill_id": bill.id, "reason": "Human Controller follow-up after authorization refusal",
        })
        return resolution.action_open_bill()

    def action_export_audit_package(self):
        if not self.env.user.has_group("portauth_odoo.group_portauth_auditor"):
            raise AccessError("Audit export requires the PortAuth Auditor role.")
        if not self:
            raise AccessError("Select at least one authorization decision to export.")
        import base64
        from datetime import datetime, timezone
        payload = {
            "format": "portauth-audit-checklist-v1",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "records": [decision._audit_package_record() for decision in self.sorted("create_date")],
        }
        attachment = self.env["ir.attachment"].sudo().create({
            "name": "portauth-audit-checklist-%s.json" % fields.Datetime.now().strftime("%Y%m%d-%H%M%S"),
            "type": "binary", "mimetype": "application/json",
            "datas": base64.b64encode(json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")),
            "res_model": self._name, "res_id": self[0].id,
        })
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % attachment.id,
                "target": "self"}

    def _audit_package_record(self):
        self.ensure_one()
        # The public export entry point checks the Auditor role. Linked
        # Controller work is intentionally private to Controller users in the
        # UI, so read only these related records with sudo for that export.
        payment_resolutions = self.sudo().resolution_ids
        procurement_resolutions = self.sudo().procurement_resolution_ids
        return {
            "decision_id": self.name, "idempotency_key": self.idempotency_key,
            "presenter_id": self.presenter_id, "operation": self.operation, "resource": self.resource,
            "verdict": self.verdict, "failing_constraint": self.failing_constraint or "",
            "engine_audit_id": self.engine_audit_id or "", "final_outcome": self.final_outcome,
            "created_at": fields.Datetime.to_string(self.create_date),
            "credential_chain": json.loads(self.chain_json or "[]"),
            "issuers": json.loads(self.issuers_json or "[]"),
            "permissions": json.loads(self.permissions_json or "[]"),
            "request_context": json.loads(self.context_json or "{}"),
            "engine_response": json.loads(self.engine_response_json or "{}"),
            "attempts": [{"number": a.attempt_number, "request_id": a.request_id, "outcome": a.outcome,
                          "started_at": fields.Datetime.to_string(a.started_at),
                          "finished_at": fields.Datetime.to_string(a.finished_at) if a.finished_at else None,
                          "detail": a.detail or "", "engine_audit_id": a.engine_audit_id or "",
                          "engine_response": json.loads(a.engine_response_json or "{}")}
                         for a in self.attempt_ids.sorted("attempt_number")],
            "controller_resolutions": [{
                "controller": r.controller_id.name, "login": r.controller_id.login,
                "state": r.state, "reason": r.reason, "bill_id": r.bill_id.id,
                "payment_id": r.payment_id.id if r.payment_id else None,
                "payment_created_by": r.payment_id.create_uid.login if r.payment_id else None,
                "completed_at": fields.Datetime.to_string(r.completed_at) if r.completed_at else None,
            } for r in payment_resolutions],
            "controller_procurement_resolutions": [{
                "controller": r.controller_id.name, "login": r.controller_id.login,
                "state": r.state, "reason": r.reason,
                "purchase_order": r.purchase_line_id.order_id.name,
                "purchase_line_id": r.purchase_line_id.id,
                "resulting_product": r.resulting_product_id.display_name if r.resulting_product_id else None,
                "resulting_unit_price": r.resulting_unit_price if r.state == "completed" else None,
                "completed_at": fields.Datetime.to_string(r.completed_at) if r.completed_at else None,
            } for r in procurement_resolutions],
        }

    _idempotency_unique = models.Constraint(
        "UNIQUE(presenter_id, idempotency_key)", "An idempotency key can identify only one PortAuth decision."
    )
    _local_id_unique = models.Constraint(
        "UNIQUE(name)", "The local PortAuth decision ID must be unique."
    )

    @api.model
    @api.readonly
    def lookup_native(self, idempotency_key):
        """Return native evidence for the authenticated presenter and exact key."""
        if not isinstance(idempotency_key, str) or not idempotency_key:
            raise AccessError("A valid idempotency key is required.")
        presenter = self.env.user.sudo().portauth_agent_id
        is_auditor = self.env.user.has_group("base.group_system")
        if not presenter and not is_auditor:
            raise AccessError("PortAuth evidence lookup requires an authenticated agent or auditor.")
        domain = [("idempotency_key", "=", idempotency_key)]
        if not is_auditor:
            domain.append(("presenter_id", "=", presenter))
        decisions = self.sudo().search(domain, limit=2)
        if len(decisions) > 1:
            raise AccessError("Ambiguous key: use the namespace-scoped auditor API.")
        decision = decisions
        if not decision or (not is_auditor and decision.presenter_id != presenter):
            raise AccessError("No PortAuth evidence is available for this key and presenter.")
        return decision._native_result()

    @api.model
    @api.readonly
    def evidence_preflight(self):
        from .. import guard
        from odoo.addons.portauth_odoo.portauth_chain.profiles import BUYER_AUDIENCE
        if not self.env.is_admin():
            raise AccessError("Only administrators may inspect evidence capabilities.")
        module = self.env["ir.module.module"].search([("name", "=", "portauth_odoo")], limit=1)
        ready = callable(getattr(guard, "execute_authorized", None)) and "portauth.receipt" in self.env
        return {"capabilities": ["native_evidence", "idempotent_payment"] if ready else [],
                "audience": os.environ.get("PORTAUTH_EVALUATOR_ID", BUYER_AUDIENCE),
                "versions": {"odoo": odoo.release.version, "portauth_odoo": module.latest_version or ""}}

    @api.model
    @api.readonly
    def scenario_evidence(self, namespace, queries=None):
        """Auditor-only reads bound to actual scenario resources and stage identities."""
        from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS
        if not self.env.is_admin():
            raise AccessError("Only administrators may export scenario evidence.")
        if not isinstance(namespace, str) or not namespace:
            raise AccessError("A scenario namespace is required.")
        scenario = self.env["portauth.finance.scenario"].search([("namespace", "=", namespace)], limit=1)
        if not scenario or not scenario.po_id or not scenario.line_id or not scenario.bill_id:
            raise AccessError("Unknown or incomplete scenario namespace.")
        targets = {
            "amend": ("purchase_order:write_line", f"/purchase-orders/{scenario.po_id.name}/lines/{scenario.line_id.id}", AGENTS["procurement"]),
            "post": ("vendor_bill:post", f"/vendor-bills/{scenario.bill_id.id}", AGENTS["ap"]),
            "pay": ("vendor_payment:register", f"/vendor-bills/{scenario.bill_id.id}/payments", AGENTS["payments"]),
        }
        if queries is None:
            operation, resource, presenter = targets["pay"]
            return {"payment_decision_count": self.search_count([
                ("operation", "=", operation), ("resource", "=", resource), ("presenter_id", "=", presenter)])}
        if not isinstance(queries, list) or len(queries) > 32:
            raise AccessError("A bounded list of evidence queries is required.")
        decisions, originals, seen = [], [], set()
        for query in queries:
            if (not isinstance(query, dict) or set(query) != {"receiver", "idempotency_key", "action"}
                    or query["receiver"] != "Odoo" or query["action"] not in targets
                    or not isinstance(query["idempotency_key"], str) or not query["idempotency_key"]
                    or query["idempotency_key"] in seen):
                raise AccessError("Invalid or duplicate scenario evidence query.")
            seen.add(query["idempotency_key"])
            operation, resource, presenter = targets[query["action"]]
            decision = self.search([("idempotency_key", "=", query["idempotency_key"]),
                                    ("presenter_id", "=", presenter), ("operation", "=", operation),
                                    ("resource", "=", resource)], limit=1)
            if not decision:
                continue
            decisions.append(decision._native_result())
            originals.append({
                "decision_id": decision.name,
                "presenter_id": decision.presenter_id, "operation": decision.operation, "resource": decision.resource,
                "chain": json.loads(decision.chain_json), "issuers": json.loads(decision.issuers_json),
                "permissions": json.loads(decision.permissions_json), "context": json.loads(decision.context_json),
                "engine_response": json.loads(decision.engine_response_json or "{}"),
                "attempts": [{"request_id": a.request_id, "number": a.attempt_number, "outcome": a.outcome,
                              "detail": a.detail or "", "audit_record_id": a.engine_audit_id or "",
                              "engine_response": json.loads(a.engine_response_json or "{}")}
                             for a in decision.attempt_ids.sorted("attempt_number")],
                "outcome": decision.final_outcome,
            })
        return {"decisions": decisions, "originals": originals}

    def _native_result(self):
        self.ensure_one()
        status = {"permit": "PERMIT", "deny": "DENY", "error": "ERROR", "pending": "ERROR"}[self.verdict]
        return {
            "receiver": "Odoo", "idempotency_key": self.idempotency_key,
            "status": status,
            "constraint": self.failing_constraint or "",
            "decision_id": self.name,
            "audit_record_id": self.engine_audit_id or "",
            "outcome": self.final_outcome,
            "attempts": [
                {"number": attempt.attempt_number, "outcome": attempt.outcome}
                for attempt in self.attempt_ids.sorted("attempt_number")
            ],
        }


class PortAuthAttempt(models.Model):
    _name = "portauth.attempt"
    _description = "PortAuth business transaction attempt"
    _order = "decision_id, attempt_number"

    decision_id = fields.Many2one(
        "portauth.decision", required=True, readonly=True, ondelete="cascade", index=True
    )
    request_id = fields.Char(required=True, readonly=True, copy=False, index=True)
    attempt_number = fields.Integer(required=True, readonly=True)
    outcome = fields.Selection(
        [
            ("pending", "Pending"), ("committed", "Committed"),
            ("rolled_back", "Rolled back"), ("denied", "Denied"),
            ("error", "Error"), ("replayed", "Replayed"), ("checked", "Checked only"),
        ],
        required=True, readonly=True, default="pending", index=True,
    )
    started_at = fields.Datetime(required=True, readonly=True, default=fields.Datetime.now)
    finished_at = fields.Datetime(readonly=True)
    detail = fields.Char(readonly=True)
    engine_audit_id = fields.Char(readonly=True)
    engine_response_json = fields.Text(readonly=True)
    engine_response_pretty_json = fields.Text(
        string="Formatted engine response", compute="_compute_engine_response_pretty_json")

    @api.depends("engine_response_json")
    def _compute_engine_response_pretty_json(self):
        for attempt in self:
            attempt.engine_response_pretty_json = pretty_json(attempt.engine_response_json)

    _request_unique = models.Constraint(
        "UNIQUE(request_id)", "The PortAuth attempt request ID must be unique."
    )
    _decision_attempt_unique = models.Constraint(
        "UNIQUE(decision_id, attempt_number)", "Attempt numbers must be unique within a decision."
    )


class PortAuthReceipt(models.Model):
    _name = "portauth.receipt"
    _description = "Atomic PortAuth business receipt"

    # Plain IDs deliberately avoid cross-cursor foreign-key checks: Odoo's
    # repeatable-read business snapshot predates independently committed evidence.
    decision_id = fields.Integer(required=True, index=True)
    attempt_id = fields.Integer(required=True)
    business_result_json = fields.Text(required=True)
    _decision_unique = models.Constraint("UNIQUE(decision_id)", "One committed receipt per logical action.")


class PortAuthTrustedIssuer(models.Model):
    _name = "portauth.trusted_issuer"
    _description = "PortAuth trusted credential issuer"
    _order = "issuer_id"

    name = fields.Char(required=True)
    issuer_id = fields.Char(required=True, readonly=True, index=True)
    jwks_uri = fields.Char(string="JWKS URI", required=True, readonly=True)
    public_key_json = fields.Text(string="Pinned public key", readonly=True)
    active = fields.Boolean(default=True, required=True)

    _issuer_unique = models.Constraint(
        "UNIQUE(issuer_id)", "A PortAuth trusted issuer can be registered only once."
    )
