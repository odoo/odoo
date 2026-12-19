"""Safe, bounded denial diagnostics shared by Odoo guard tests and callers."""

from __future__ import annotations

import math
import re

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult

_FIELDS = frozenset({"vendorRef", "amount", "committedAmount", "priceIncreasePct", "journalCode", "billId", "timestamp",
                     "authorizationContext.poId", "authorizationContext.lineId",
                     "authorizationContext.originalPrice", "authorizationContext.currency"})
_TYPES = frozenset({"NumericLimitConstraint", "TemporalWindowConstraint", "EnumeratedListConstraint",
                    "StringPatternConstraint", "CumulativeLimitConstraint", "UsageLimitConstraint"})
_RESULT_KEYS = ("constraintResults", "constraint_results", "statefulConstraintResults",
                "statefulResults", "stateful_results")


def failing_constraint(result: AuthorizationResult) -> str:
    """Return one bounded, safe field/type for a failed engine constraint."""
    response = result.response if isinstance(result.response, dict) else {}
    for key in _RESULT_KEYS:
        results = response.get(key)
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict) or item.get("pass") is not False:
                continue
            field, kind = item.get("field"), item.get("type")
            if isinstance(field, str) and field in _FIELDS:
                return field
            if isinstance(kind, str) and kind in _TYPES:
                return kind
            if isinstance(kind, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}Constraint", kind):
                return kind
    return ""


def denial_message(operation: str, result: AuthorizationResult, *, secrets=()) -> str:
    def safe(value, fallback="unavailable", *, limit=96):
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return fallback
        if isinstance(value, float) and not math.isfinite(value):
            return fallback
        text = " ".join(str(value).split())
        for secret in secrets:
            if isinstance(secret, str) and secret:
                text = text.replace(secret, "[redacted]")
        text = re.sub(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[redacted]", text)
        return text[:limit] or fallback

    audit_id = result.decision_id
    if not isinstance(audit_id, str) or not re.fullmatch(r"[A-Za-z0-9:_-]{1,128}", audit_id):
        audit_id = "unavailable"
    reason = result.error
    if not isinstance(reason, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", reason):
        reason = "authorization_denied"
    message = f"PortAuth denied {operation}; decision_id={safe(audit_id, limit=128)}; reason={reason}"
    response = result.response if isinstance(result.response, dict) else {}
    for key in _RESULT_KEYS:
        results = response.get(key)
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict) or item.get("pass") is not False:
                continue
            field = item.get("field")
            kind = item.get("type")
            if isinstance(field, str) and field in _FIELDS:
                name = field
            elif isinstance(kind, str) and kind in _TYPES:
                name = kind
            elif isinstance(kind, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}Constraint", kind):
                # The engine deliberately rejects unsupported types; keep that
                # type identifiable without echoing arbitrary response text.
                name = safe(kind)
            else:
                name = "unspecified"
            return (message + f"; constraint={name}; expected={safe(item.get('expected'))}"
                    + f"; actual={safe(item.get('actual'))}")[:512]
    # Engine messages can echo arbitrary request data; never relay them wholesale.
    return (message + "; constraint=not_evaluated")[:512]
