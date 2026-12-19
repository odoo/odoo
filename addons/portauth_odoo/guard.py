"""Odoo's fail-closed adapter to the shared PortAuth authorization client."""

import os
import contextvars

_execution = contextvars.ContextVar("portauth_execution", default=None)

from odoo.exceptions import AccessError

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult, authorize
from odoo.addons.portauth_odoo.portauth_chain.denials import denial_message

from . import evidence, ingress

# Keep this below the caller's 10-second request timeout so the application can
# return a definite fail-closed result if the verifier is unavailable. Hosted
# engines can take more than two seconds while producing durable audit evidence.
VERIFIER_TIMEOUT = 8.0


def reject(operation, reason, *, result=None, headers=None):
    result = result if result is not None else AuthorizationResult(False, error=reason)
    secrets = (*headers.chain, headers.raw_chain, headers.idempotency_key) if headers else ()
    raise AccessError(denial_message(operation, result, secrets=secrets))


def request_headers(operation):
    headers = ingress.current()
    if headers is None:
        reject(operation, "ingress_missing")
    return headers


def require_authorized(env, operation, resource, context):
    headers = request_headers(operation)
    # Only this administrator-managed configuration read is elevated, never business records.
    presenter = env.user.sudo().portauth_agent_id
    if not presenter:
        reject(operation, "agent_identity_missing", headers=headers)
    active = _execution.get()
    if active is not None:
        if active["operation"] != operation or active["resource"] != resource or active["result"] is not None:
            reject(operation, "authorization_scope_changed", headers=headers)
        result = evidence.authorize_claim(env, active["claim"], context=context, authorize_call=lambda: authorize(
            credentials=headers.chain, presenter_id=presenter, operation=operation,
            resource=resource, context=context, idempotency_key=headers.idempotency_key,
            engine_url=os.environ.get("PORTAUTH_ENGINE_URL", "http://portauth-engine:3200"), timeout=VERIFIER_TIMEOUT))
        active["result"] = result
        if not result.allowed:
            reject(operation, result.error, result=result, headers=headers)
        return result
    result = evidence.authorize_once(
        env,
        headers=headers,
        presenter_id=presenter,
        operation=operation,
        resource=resource,
        context=context,
        authorize_call=lambda: authorize(
            credentials=headers.chain, presenter_id=presenter, operation=operation,
            resource=resource, context=context, idempotency_key=headers.idempotency_key,
            engine_url=os.environ.get("PORTAUTH_ENGINE_URL", "http://portauth-engine:3200"),
            timeout=VERIFIER_TIMEOUT,
        ),
    )
    if not result.allowed:
        reject(operation, result.error, result=result, headers=headers)
    return result


def preview_authorization(env, operation, resource, context):
    """Evaluate and persist a non-mutating preview with the normal agent identity."""
    headers = request_headers(operation)
    if not ingress.is_agent(env.user):
        reject(operation, "agent_identity_missing", headers=headers)
    presenter = env.user.sudo().portauth_agent_id
    if not presenter:
        reject(operation, "agent_identity_missing", headers=headers)
    result = authorize(
        credentials=headers.chain, presenter_id=presenter, operation=operation,
        resource=resource, context=context, idempotency_key=headers.idempotency_key,
        engine_url=os.environ.get("PORTAUTH_ENGINE_URL", "http://portauth-engine:3200"),
        timeout=VERIFIER_TIMEOUT)
    if result.decision_id:
        evidence.record_preview(
            env, key=headers.idempotency_key, presenter_id=presenter,
            operation=operation, resource=resource, context=context,
            chain=headers.chain, result=result)
    from odoo.addons.portauth_odoo.portauth_chain.denials import failing_constraint
    reason = failing_constraint(result) or result.error or "authorization_denied"
    unavailable = reason in {"verifier_unavailable", "invalid_response", "tier1_revocation_unavailable"}
    if not result.decision_id:
        unavailable = True
    return {"status": "ERROR" if unavailable else ("PERMIT" if result.allowed else "DENY"),
            "constraint": "" if result.allowed and not unavailable else reason,
            "decision_id": result.decision_id or "", "audit_record_id": result.decision_id or "",
            "outcome": "checked" if result.allowed and not unavailable else (
                "not_committed" if unavailable else "denied")}


def remember_result(env, authorization, value):
    evidence.remember_business_result(env, authorization, value)


def execute_authorized(env, *, operation, resource, fingerprint_data, action):
    """Replay committed requests before business-state checks; require one live authorization."""
    headers = request_headers(operation)
    presenter = env.user.sudo().portauth_agent_id
    if not presenter:
        reject(operation, "agent_identity_missing", headers=headers)
    from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS
    expected_presenter = {"vendor_bill:post": AGENTS["ap"], "vendor_payment:register": AGENTS["payments"]}.get(operation)
    if expected_presenter and presenter != expected_presenter:
        reject(operation, "stage_presenter_mismatch", headers=headers)
    claim, needs_authorization = evidence.claim_action(
        env, headers=headers, presenter_id=presenter, operation=operation,
        resource=resource, context=fingerprint_data)
    if not needs_authorization:
        if claim.allowed and claim.replayed:
            return claim.business_result
        reject(operation, claim.error, result=claim, headers=headers)
    state = {"claim": claim, "result": None, "operation": operation, "resource": resource}
    token = _execution.set(state)
    try:
        with env.cr.savepoint():
            value = action()
            if state["result"] is None or not state["result"].allowed:
                reject(operation, "authorization_missing", headers=headers)
            remember_result(env, state["result"], value)
            return value
    except Exception:
        evidence._finish(env.registry, claim._record_id, claim._attempt_id, "rolled_back")
        raise
    finally:
        _execution.reset(token)
