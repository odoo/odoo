"""Durable decision/idempotency lifecycle for protected Odoo mutations.

Evidence writes use short, independent cursors. They never commit the business
cursor, so a decision and its attempt remain observable after the protected
transaction rolls back.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from odoo import SUPERUSER_ID

try:
    from psycopg2 import errors as pg_errors
except ImportError:  # pragma: no cover - Odoo always installs psycopg2
    pg_errors = None


OWN_CURSOR_RETRIES = 3


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _claims(chain: tuple[str, ...]) -> tuple[list[str], list[Any]]:
    """Extract evidence fields without treating unverified claims as authority."""
    issuers, permissions = [], []
    for token in chain:
        try:
            part = token.split(".")[1]
            payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        except (IndexError, ValueError, TypeError, UnicodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            issuer = payload.get("iss")
            if isinstance(issuer, str):
                issuers.append(issuer)
            permission = payload.get("permissions")
            if permission is not None:
                permissions.append(permission)
    return issuers, permissions


def _fingerprint(presenter_id: str, operation: str, resource: str, context: dict, chain: tuple[str, ...]) -> str:
    document = {
        "presenter_id": presenter_id,
        "operation": operation,
        "resource": resource,
        "context": context,
        "chain": list(chain),
    }
    return hashlib.sha256(_json(document).encode()).hexdigest()


def _retryable(exc: Exception) -> bool:
    if pg_errors is None:
        return False
    return isinstance(exc, (pg_errors.SerializationFailure, pg_errors.DeadlockDetected))


def _own_cursor(registry, callback: Callable[[Any], Any]):
    for attempt in range(OWN_CURSOR_RETRIES):
        try:
            with registry.cursor() as cr:
                value = callback(cr)
                cr.commit()
                return value
        except Exception as exc:
            if not _retryable(exc) or attempt + 1 == OWN_CURSOR_RETRIES:
                raise
            time.sleep(0.01 * (attempt + 1))
    raise AssertionError("unreachable")


def _row(cr, decision_id: int | None = None, key: str | None = None, presenter_id: str | None = None):
    if decision_id is not None:
        cr.execute(
            """SELECT id, name, idempotency_key, presenter_id, request_fingerprint,
                      verdict, failing_constraint, engine_audit_id,
                      engine_response_json, final_outcome, business_result_json
                 FROM portauth_decision WHERE id = %s""",
            [decision_id],
        )
    else:
        cr.execute(
            """SELECT id, name, idempotency_key, presenter_id, request_fingerprint,
                      verdict, failing_constraint, engine_audit_id,
                      engine_response_json, final_outcome, business_result_json
                 FROM portauth_decision WHERE idempotency_key = %s AND presenter_id = %s""",
            [key, presenter_id],
        )
    values = cr.fetchone()
    if not values:
        return None
    columns = (
        "id", "name", "idempotency_key", "presenter_id", "request_fingerprint",
        "verdict", "failing_constraint", "engine_audit_id", "engine_response_json",
        "final_outcome", "business_result_json",
    )
    return dict(zip(columns, values))


def _claim(registry, *, key: str, presenter_id: str, operation: str, resource: str,
           context: dict, chain: tuple[str, ...], fingerprint: str):
    issuers, permissions = _claims(chain)
    local_id = str(uuid.uuid4())

    def transaction(cr):
        cr.execute(
            """INSERT INTO portauth_decision
                   (name, idempotency_key, presenter_id, operation, resource,
                    request_fingerprint, chain_json, issuers_json, permissions_json,
                    context_json, verdict, final_outcome,
                    create_uid, create_date, write_uid, write_date)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       'pending', 'pending', %s, NOW(), %s, NOW())
               ON CONFLICT (presenter_id, idempotency_key) DO NOTHING
               RETURNING id""",
            [
                local_id, key, presenter_id, operation, resource, fingerprint,
                _json(list(chain)), _json(issuers), _json(permissions), _json(context),
                SUPERUSER_ID, SUPERUSER_ID,
            ],
        )
        inserted = cr.fetchone()
        decision = _row(cr, decision_id=inserted[0]) if inserted else _row(cr, key=key, presenter_id=presenter_id)
        return decision, bool(inserted)

    return _own_cursor(registry, transaction)


def _new_attempt(registry, decision_id: int, outcome: str = "pending", detail: str | None = None,
                 claim_retry: bool = False):
    request_id = str(uuid.uuid4())

    def transaction(cr):
        cr.execute("SELECT id, final_outcome FROM portauth_decision WHERE id = %s FOR UPDATE", [decision_id])
        locked = cr.fetchone()
        if not locked:
            raise RuntimeError("PortAuth decision disappeared while creating an attempt")
        if claim_retry and locked[1] not in {"rolled_back", "error"}:
            return None
        if claim_retry:
            cr.execute(
                """UPDATE portauth_decision
                      SET final_outcome = 'pending', write_uid = %s, write_date = NOW()
                    WHERE id = %s""",
                [SUPERUSER_ID, decision_id],
            )
        cr.execute(
            "SELECT COALESCE(MAX(attempt_number), 0) + 1 FROM portauth_attempt WHERE decision_id = %s",
            [decision_id],
        )
        number = cr.fetchone()[0]
        cr.execute(
            """INSERT INTO portauth_attempt
                   (decision_id, request_id, attempt_number, outcome, started_at, finished_at, detail,
                    create_uid, create_date, write_uid, write_date)
               VALUES (%s, %s, %s, %s, NOW(), CASE WHEN %s = 'pending' THEN NULL ELSE NOW() END, %s,
                       %s, NOW(), %s, NOW()) RETURNING id""",
            [decision_id, request_id, number, outcome, outcome, detail, SUPERUSER_ID, SUPERUSER_ID],
        )
        return cr.fetchone()[0]

    return _own_cursor(registry, transaction)


def _constraint(result) -> str:
    # Unknown constraint types are verification failures, not a failed value of
    # the attacker-supplied field name. Preserve the engine diagnostic.
    if result.error == "constraint_unknown":
        return result.error
    from odoo.addons.portauth_odoo.portauth_chain.denials import failing_constraint
    name = failing_constraint(result)
    if name:
        return name[:200]
    return (result.error or "")[:200]


def _record_engine_result(registry, decision_id: int, result, *, attempt_id: int, context: dict):
    verdict = "permit" if result.allowed else ("deny" if result.decision_id else "error")
    outcome = "pending" if result.allowed else ("denied" if verdict == "deny" else "error")
    constraint = "" if result.allowed else _constraint(result)
    response = result.response if isinstance(result.response, dict) else {}

    def transaction(cr):
        cr.execute(
            """UPDATE portauth_decision
                  SET verdict = %s, failing_constraint = %s, engine_audit_id = %s,
                      engine_response_json = %s, final_outcome = %s,
                      write_uid = %s, write_date = NOW()
                WHERE id = %s""",
            [verdict, constraint or None, result.decision_id, _json(response), outcome, SUPERUSER_ID, decision_id],
        )

        cr.execute("UPDATE portauth_decision SET context_json = %s WHERE id = %s", [_json(context), decision_id])
        cr.execute("UPDATE portauth_attempt SET engine_audit_id = %s, engine_response_json = %s, detail = %s WHERE id = %s",
                   [result.decision_id, _json(response), constraint or None, attempt_id])

    _own_cursor(registry, transaction)
    return verdict, outcome, constraint


def record_preview(env, *, key: str, presenter_id: str, operation: str,
                   resource: str, context: dict, chain: tuple[str, ...], result) -> str:
    """Persist a non-mutating permit, denial, or error as a checked decision."""
    fingerprint = _fingerprint(presenter_id, operation, resource, context, chain)
    decision, inserted = _claim(
        env.registry, key=key, presenter_id=presenter_id, operation=operation,
        resource=resource, context=context, chain=chain, fingerprint=fingerprint)
    if decision["request_fingerprint"] != fingerprint:
        raise ValueError("Preview idempotency key was reused for another request")
    if not inserted:
        return decision["name"]
    attempt_id = _new_attempt(env.registry, decision["id"], detail="Non-mutating authorization preview")
    verdict, outcome, _ = _record_engine_result(
        env.registry, decision["id"], result, attempt_id=attempt_id, context=context)
    if verdict == "permit":
        outcome = "checked"
    _finish(env.registry, decision["id"], attempt_id, outcome,
            "Non-mutating authorization preview; no purchase order changed")
    return decision["name"]


def _finish(registry, decision_id: int, attempt_id: int, outcome: str, detail: str | None = None):
    def transaction(cr):
        result_json = None
        final_outcome = outcome
        if outcome == "committed":
            cr.execute("SELECT business_result_json FROM portauth_receipt WHERE decision_id = %s AND attempt_id = %s",
                       [decision_id, attempt_id])
            receipt = cr.fetchone()
            final_outcome = "committed" if receipt else "rolled_back"
            result_json = receipt[0] if receipt else None
        cr.execute(
            """UPDATE portauth_attempt
                  SET outcome = %s, finished_at = NOW(), detail = COALESCE(%s, detail),
                      write_uid = %s, write_date = NOW()
                WHERE id = %s AND outcome = 'pending'""",
            [final_outcome, detail, SUPERUSER_ID, attempt_id],
        )
        if cr.rowcount:
            cr.execute(
                """UPDATE portauth_decision
                      SET final_outcome = %s, business_result_json = COALESCE(%s, business_result_json),
                          write_uid = %s, write_date = NOW()
                    WHERE id = %s""",
                [final_outcome, result_json, SUPERUSER_ID, decision_id],
            )

    _own_cursor(registry, transaction)


@dataclass(frozen=True)
class GuardResult:
    allowed: bool
    decision_id: str | None = None
    error: str | None = None
    message: str = ""
    http_status: int | None = None
    response: dict[str, Any] = field(default_factory=dict)
    local_decision_id: str = ""
    replayed: bool = False
    business_result: Any = None
    _record_id: int = field(default=0, repr=False)
    _attempt_id: int = field(default=0, repr=False)


def _guard_result(decision: dict, *, allowed: bool, error: str | None = None,
                  message: str = "", replayed: bool = False, attempt_id: int = 0):
    try:
        response = json.loads(decision["engine_response_json"] or "{}")
    except (ValueError, TypeError):
        response = {}
    try:
        business_result = json.loads(decision["business_result_json"]) if decision["business_result_json"] else None
    except (ValueError, TypeError):
        business_result = None
    return GuardResult(
        allowed=allowed,
        decision_id=decision["engine_audit_id"],
        error=error,
        message=message,
        response=response,
        local_decision_id=decision["name"],
        replayed=replayed,
        business_result=business_result,
        _record_id=decision["id"],
        _attempt_id=attempt_id,
    )


def claim_action(env, *, headers, presenter_id, operation, resource, context):
    """Claim stable requested inputs before adapters inspect mutable business state."""
    # Transaction locks disappear even if the worker dies without callbacks.
    # Hold the scope lock until business COMMIT/ROLLBACK, never wait on another owner.
    lock_id = int.from_bytes(hashlib.sha256(_json([presenter_id, headers.idempotency_key]).encode()).digest()[:8],
                             "big", signed=True)
    env.cr.execute("SELECT pg_try_advisory_xact_lock(%s)", [lock_id])
    if not env.cr.fetchone()[0]:
        return GuardResult(False, error="idempotency_in_progress", message="The original request is still in progress"), False
    fingerprint = _fingerprint(presenter_id, operation, resource, context, headers.chain)
    decision, inserted = _claim(
        env.registry, key=headers.idempotency_key, presenter_id=presenter_id,
        operation=operation, resource=resource, context=context,
        chain=headers.chain, fingerprint=fingerprint,
    )
    # A receipt is inserted in the business transaction. It remains authoritative
    # if the process dies after COMMIT and before its postcommit callback.
    if not inserted and decision["final_outcome"] == "pending":
        def recover(cr):
            cr.execute("SELECT attempt_id FROM portauth_receipt WHERE decision_id = %s", [decision["id"]])
            return cr.fetchone()
        receipt = _own_cursor(env.registry, recover)
        if receipt:
            _finish(env.registry, decision["id"], receipt[0], "committed")
            decision = _own_cursor(env.registry, lambda cr: _row(cr, decision_id=decision["id"]))
        else:
            # We own the transaction lock and no committed receipt exists: the
            # previous worker's transaction ended without committing this action.
            def abandon(cr):
                cr.execute("UPDATE portauth_attempt SET outcome = 'rolled_back', finished_at = NOW(), "
                           "detail = 'transaction_owner_lost' WHERE decision_id = %s AND outcome = 'pending'",
                           [decision["id"]])
                cr.execute("UPDATE portauth_decision SET final_outcome = 'rolled_back' WHERE id = %s",
                           [decision["id"]])
                return _row(cr, decision_id=decision["id"])
            decision = _own_cursor(env.registry, abandon)
    if decision["request_fingerprint"] != fingerprint:
        attempt_id = _new_attempt(env.registry, decision["id"], "error", "idempotency_key_reused")
        return _guard_result(decision, allowed=False, error="idempotency_key_reused",
                             message="Idempotency key was already used for a different action", attempt_id=attempt_id), False
    if not inserted:
        if decision["verdict"] == "permit" and decision["final_outcome"] == "committed":
            attempt_id = _new_attempt(env.registry, decision["id"], "replayed")
            return _guard_result(decision, allowed=True, replayed=True, attempt_id=attempt_id), False
        if decision["verdict"] == "deny":
            attempt_id = _new_attempt(env.registry, decision["id"], "denied")
            response = json.loads(decision["engine_response_json"] or "{}")
            return _guard_result(decision, allowed=False, error=response.get("error") or "denied",
                                 message="PortAuth reused the original denial", replayed=True, attempt_id=attempt_id), False
        if decision["final_outcome"] == "pending":
            attempt_id = _new_attempt(env.registry, decision["id"], "error", "idempotency_in_progress")
            return _guard_result(decision, allowed=False, error="idempotency_in_progress",
                                 message="The original request is still in progress", attempt_id=attempt_id), False
    attempt_id = _new_attempt(env.registry, decision["id"], claim_retry=not inserted)
    if attempt_id is None:
        return _guard_result(decision, allowed=False, error="idempotency_in_progress"), False
    result = _guard_result(decision, allowed=False, attempt_id=attempt_id)
    env.cr.postrollback.add(lambda: _finish(env.registry, result._record_id, result._attempt_id, "rolled_back"))
    return result, True


def authorize_claim(env, claim, *, context, authorize_call):
    # A rolled-back business attempt must recheck expiry and revocation. Its
    # previous permit never authorizes a new mutation.
    engine_result = authorize_call()
    verdict, outcome, _ = _record_engine_result(
        env.registry, claim._record_id, engine_result, attempt_id=claim._attempt_id, context=context)
    decision = _own_cursor(env.registry, lambda cr: _row(cr, decision_id=claim._record_id))
    if verdict != "permit":
        _finish(env.registry, claim._record_id, claim._attempt_id, outcome)
        return _guard_result(decision, allowed=False, error=engine_result.error,
                             message=engine_result.message, attempt_id=claim._attempt_id)
    result = _guard_result(decision, allowed=True, attempt_id=claim._attempt_id)
    env.cr.postcommit.add(lambda: _finish(env.registry, result._record_id, result._attempt_id, "committed"))
    return result


def authorize_once(env, *, headers, presenter_id, operation, resource, context, authorize_call):
    result, needs_authorization = claim_action(
        env, headers=headers, presenter_id=presenter_id, operation=operation, resource=resource, context=context)
    return authorize_claim(env, result, context=context, authorize_call=authorize_call) if needs_authorization else result


def remember_business_result(env, result: GuardResult, value: Any) -> None:
    """Write the receipt on the SAME cursor as the business mutation, never commit."""
    if result.replayed:
        return
    encoded = _json(value)
    env.cr.execute(
        """INSERT INTO portauth_receipt (decision_id, attempt_id, business_result_json,
                   create_uid, create_date, write_uid, write_date)
             VALUES (%s, %s, %s, %s, NOW(), %s, NOW())
             ON CONFLICT (decision_id) DO NOTHING""",
        [result._record_id, result._attempt_id, encoded, SUPERUSER_ID, SUPERUSER_ID])
