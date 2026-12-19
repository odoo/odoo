"""Transaction-local enqueueing and a mock-only delivery adapter.

No network request is made by this module. Real adapters must implement their
own authenticated transport and remote idempotency/reconciliation contract.
"""
import hashlib
import json
import uuid
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


def canonical_payload(payload, env):
    """Validate the v1 envelope and return a stable, bounded JSON encoding."""
    if not isinstance(payload, dict):
        raise ValidationError(env._("The integration payload must be a JSON object."))
    if set(payload) != {"schema_version", "event_type", "data"}:
        raise ValidationError(env._("Use schema_version, event_type and data only."))
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise ValidationError(env._("Only integration schema version 1 is supported."))
    event_type = payload["event_type"]
    if not isinstance(event_type, str) or not event_type or len(event_type) > 128:
        raise ValidationError(env._("An event type of at most 128 characters is required."))
    if not isinstance(payload["data"], dict):
        raise ValidationError(env._("The data member must be a JSON object."))
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValidationError(env._("The payload must contain finite JSON values.")) from exc
    if len(encoded.encode("utf-8")) > 65536:
        raise ValidationError(env._("The integration payload exceeds 64 KiB."))
    return encoded


class MgIntegrationConnector(models.Model):
    _name = "mg.integration.connector"
    _inherit = "mg.company.mixin"
    _description = "MG Integration Connector (Mock Only)"
    _check_company_auto = True

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    adapter = fields.Selection([("mock", "Mock — no external connection")],
                               required=True, default="mock")
    max_attempts = fields.Integer(default=3, required=True)
    retry_minutes = fields.Integer(default=5, required=True)
    mock_failures = fields.Integer(default=0,
        help="Simulation: fail this many delivery attempts before returning a mock receipt.")

    _valid_settings = models.Constraint(
        "CHECK(max_attempts > 0 AND retry_minutes > 0 AND mock_failures >= 0)",
        "Attempts and retry interval must be positive; simulated failures cannot be negative.",
    )

    def _deliver(self, message, attempt):
        self.ensure_one()
        if self.adapter != "mock":
            raise UserError(_("No tested transport adapter is installed."))
        if attempt <= self.mock_failures:
            return False, "Simulated transport failure (mock adapter)."
        return True, "MOCK:%s" % message.correlation_id


class MgIntegrationMessage(models.Model):
    _name = "mg.integration.message"
    _inherit = "mg.company.mixin"
    _description = "MG Transactional Integration Outbox"
    _order = "id desc"
    _rec_name = "idempotency_key"
    _check_company_auto = True

    connector_id = fields.Many2one("mg.integration.connector", required=True,
                                  check_company=True, ondelete="restrict")
    idempotency_key = fields.Char(required=True, copy=False, index=True)
    correlation_id = fields.Char(required=True, copy=False, index=True)
    payload = fields.Json(required=True, copy=False)
    payload_digest = fields.Char(required=True, readonly=True, copy=False)
    state = fields.Selection([("pending", "Pending"), ("retry", "Retry scheduled"),
                              ("done", "Mock delivered"), ("dead", "Dead letter")],
                             required=True, default="pending", readonly=True, index=True)
    attempts = fields.Integer(default=0, readonly=True)
    next_attempt_at = fields.Datetime(default=fields.Datetime.now, readonly=True, index=True)
    processed_at = fields.Datetime(readonly=True)
    receipt = fields.Char(readonly=True)
    last_error = fields.Char(readonly=True)
    attempt_ids = fields.One2many("mg.integration.attempt", "message_id", readonly=True)

    _company_key_unique = models.Constraint(
        "UNIQUE(company_id, idempotency_key)",
        "The idempotency key must be unique within the company.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        allowed = {"connector_id", "company_id", "idempotency_key", "correlation_id", "payload"}
        clean = []
        for vals in vals_list:
            if set(vals) - allowed:
                raise AccessError(_("Outbox status, receipts and attempts are managed by the worker."))
            connector = self.env["mg.integration.connector"].browse(vals.get("connector_id")).exists()
            if not connector:
                raise ValidationError(_("A connector is required."))
            connector.check_access("read")
            if not connector.active:
                raise ValidationError(_("The connector is inactive."))
            company = connector.company_id
            if company not in self.env.companies:
                raise AccessError(_("The connector company is not enabled for this session."))
            if vals.get("company_id", company.id) != company.id:
                raise ValidationError(_("Message and connector must belong to the same company."))
            key = vals.get("idempotency_key")
            if not isinstance(key, str) or not key.strip() or len(key) > 128:
                raise ValidationError(_("An idempotency key of at most 128 characters is required."))
            encoded = canonical_payload(vals.get("payload"), self.env)
            correlation = vals.get("correlation_id") or str(uuid.uuid4())
            if not isinstance(correlation, str) or len(correlation) > 128:
                raise ValidationError(_("The correlation ID must be at most 128 characters."))
            clean.append({
                "connector_id": connector.id, "company_id": company.id,
                "idempotency_key": key, "correlation_id": correlation,
                "payload": json.loads(encoded),
                "payload_digest": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                "state": "pending", "attempts": 0,
                "next_attempt_at": fields.Datetime.now(),
                "processed_at": False, "receipt": False, "last_error": False,
            })
        return super().create(clean)

    @api.model
    def enqueue(self, connector_id, idempotency_key, payload, correlation_id=None):
        """Enqueue in the caller's transaction; return the existing ID on replay.

        The native company row lock serializes deduplication. A competing caller
        may receive Odoo's LockError and retry its entire transaction. The SQL
        uniqueness constraint also covers callers using ordinary ORM create().
        """
        self.check_access("create")
        connector = self.env["mg.integration.connector"].browse(connector_id).exists()
        if not connector:
            raise ValidationError(_("The connector does not exist."))
        connector.check_access("read")
        company = connector.company_id
        if company not in self.env.companies:
            raise AccessError(_("The connector company is not enabled for this session."))
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 128:
            raise ValidationError(_("An idempotency key of at most 128 characters is required."))
        encoded = canonical_payload(payload, self.env)
        company.lock_for_update(allow_referencing=True)
        existing = self.search([("company_id", "=", company.id),
                                ("idempotency_key", "=", idempotency_key)], limit=1)
        if existing:
            digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            if existing.connector_id != connector or existing.payload_digest != digest:
                raise ValidationError(_("This idempotency key was already used for different content."))
            return existing.id
        return self.create({"connector_id": connector.id, "idempotency_key": idempotency_key,
                            "payload": payload, "correlation_id": correlation_id}).id

    def write(self, vals):
        raise AccessError(_("Outbox messages are immutable. Use the worker actions."))

    def unlink(self):
        raise AccessError(_("Outbox messages are retained for reconciliation."))

    def copy(self, default=None):
        raise AccessError(_("Enqueue a new message with a new idempotency key."))

    def _check_worker_access(self):
        if not self.env.su and not self.env.user.has_group(
                "mg_logistics_integration.group_integration_manager"):
            raise AccessError(_("Only an integration manager can process the outbox."))

    def action_process(self):
        self._check_worker_access()
        self.check_access("write")
        self._process()
        return True

    def action_retry(self):
        self._check_worker_access()
        self.check_access("write")
        for message in self:
            message.lock_for_update()
            message.invalidate_recordset()
            if message.state != "dead":
                raise UserError(_("Only dead-letter messages can be released for retry."))
            # Keep attempt history; a retry is one new authorized attempt even
            # if the configured maximum has already been reached.
            super(MgIntegrationMessage, message).write({
                "state": "retry", "next_attempt_at": fields.Datetime.now(),
                "last_error": False,
            })
        return True

    def _process(self):
        self._check_worker_access()
        now = fields.Datetime.now()
        for message in self.try_lock_for_update():
            message.invalidate_recordset()
            if message.state not in ("pending", "retry") or message.next_attempt_at > now:
                continue
            if not message.connector_id.active:
                continue
            attempt = message.attempts + 1
            success, detail = message.connector_id._deliver(message, attempt)
            # Both the simulated receipt and state change share one DB transaction.
            values = {"attempts": attempt}
            if success:
                values.update(state="done", receipt=detail, processed_at=now,
                              next_attempt_at=False, last_error=False)
            else:
                dead = attempt >= message.connector_id.max_attempts
                values.update(state="dead" if dead else "retry", last_error=detail,
                    next_attempt_at=False if dead else now + timedelta(
                        minutes=message.connector_id.retry_minutes))
            self.env["mg.integration.attempt"]._record(message, attempt, success, detail)
            super(MgIntegrationMessage, message).write(values)

    @api.model
    def _cron_process(self):
        self._check_worker_access()
        due = self.search([("state", "in", ["pending", "retry"]),
                           ("next_attempt_at", "<=", fields.Datetime.now())],
                          order="next_attempt_at, id", limit=100)
        due._process()


class MgIntegrationAttempt(models.Model):
    _name = "mg.integration.attempt"
    _description = "MG Integration Delivery Attempt"
    _order = "id desc"

    message_id = fields.Many2one("mg.integration.message", required=True,
                                ondelete="restrict", readonly=True)
    company_id = fields.Many2one(related="message_id.company_id", store=True, readonly=True)
    attempt = fields.Integer(required=True, readonly=True)
    success = fields.Boolean(readonly=True)
    detail = fields.Char(readonly=True)
    attempted_at = fields.Datetime(default=fields.Datetime.now, readonly=True)

    _message_attempt_unique = models.Constraint(
        "UNIQUE(message_id, attempt)", "This delivery attempt is already recorded.")

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_("Delivery attempts can only be recorded by the worker."))

    @api.model
    def _record(self, message, attempt, success, detail):
        message._check_worker_access()
        return super().create({"message_id": message.id, "attempt": attempt,
                               "success": success, "detail": detail})

    def write(self, vals):
        raise AccessError(_("Delivery attempt history is immutable."))

    def unlink(self):
        raise AccessError(_("Delivery attempt history is retained for reconciliation."))
