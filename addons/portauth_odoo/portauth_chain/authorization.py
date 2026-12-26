"""Single entry point for PortAuth authorization, usable without Odoo.

``decision_id`` is PortAuth's returned auditRecordId, never a locally minted ID.
Callers supply trusted operation/resource/context values; PortAuth alone verifies
credentials, permissions and constraints. No decision or replay cache is kept.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Any, Callable
from urllib import error, request
from urllib.parse import urlsplit


@dataclass(frozen=True)
class AuthorizationResult:
    allowed: bool
    decision_id: str | None = None
    error: str | None = None
    message: str = ""
    http_status: int | None = None
    response: dict[str, Any] = field(default_factory=dict)


def _invalid() -> AuthorizationResult:
    return AuthorizationResult(False, error="invalid_input", message="Invalid authorization input")


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _evaluation_request(*, credentials, presenter_id, operation, resource, context,
                        idempotency_key, engine_url, timeout):
    if not all(_text(value) for value in (presenter_id, operation, resource, engine_url)):
        return None
    if isinstance(credentials, str):
        if not _text(credentials):
            return None
        envelope, endpoint = {"credential": credentials}, "/evaluate"
    elif isinstance(credentials, (list, tuple)) and credentials and all(_text(c) for c in credentials):
        envelope, endpoint = {"credentials": list(credentials)}, "/evaluate/batch"
    else:
        return None
    if context is not None and (not isinstance(context, dict) or "action" in context or "resource" in context):
        return None
    if idempotency_key is not None and (
        not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key) <= 128
        or any(not 33 <= ord(c) <= 126 for c in idempotency_key)
    ):
        return None
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        return None
    try:
        url = urlsplit(engine_url)
        if url.scheme not in ("http", "https") or not url.netloc or url.query or url.fragment:
            return None
        body = json.dumps(
            {**envelope, "presenterId": presenter_id,
             "requestContext": {**(context or {}), "action": operation, "resource": resource}},
            allow_nan=False,
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        return request.Request(
            engine_url.rstrip("/") + endpoint, data=body, headers=headers, method="POST")
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return None


def _send(http_request, *, timeout, opener):
    try:
        with (opener or request.urlopen)(http_request, timeout=timeout) as response:
            return getattr(response, "status", 200), response.read()
    except error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        except (OSError, HTTPException):
            return exc.code, b""
        finally:
            exc.close()
    except (error.URLError, TimeoutError, OSError, ValueError, HTTPException):
        return None


def _authorization_result(status, raw) -> AuthorizationResult:
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        return AuthorizationResult(False, error="invalid_response", message="PortAuth returned invalid JSON",
                                   http_status=status)
    valid = (isinstance(result, dict) and isinstance(result.get("decision"), str)
             and result["decision"] in ("allow", "deny") and _text(result.get("auditRecordId"))
             and all(result.get(key) is None or isinstance(result[key], str) for key in ("error", "message"))
             and (result["decision"] != "allow" or not result.get("error")))
    success = isinstance(status, int) and 200 <= status < 300
    if not valid or (not success and result["decision"] != "deny"):
        return AuthorizationResult(False, error="invalid_response",
                                   message="PortAuth returned no valid authorization decision",
                                   http_status=status)
    code, message = result.get("error"), result.get("message")
    return AuthorizationResult(
        allowed=success and result["decision"] == "allow", decision_id=result["auditRecordId"],
        error=code if isinstance(code, str) else (None if success else "verifier_error"),
        message=message if isinstance(message, str) else "", http_status=status, response=result,
    )


def authorize(
    *, credentials: str | list[str] | tuple[str, ...], presenter_id: str,
    operation: str, resource: str, context: dict[str, Any] | None = None,
    idempotency_key: str | None = None, engine_url: str = "http://127.0.0.1:3200",
    timeout: float = 5.0, opener: Callable[..., Any] | None = None,
) -> AuthorizationResult:
    """Build an evaluation request and return a fail-closed authorization result.

    A string uses /evaluate; a list or tuple uses /evaluate/batch, even for
    one link. Pass ingress.current().chain for Odoo chain requests. HTTP errors
    never authorize; a valid engine denial can still carry its audit identifier.
    """
    http_request = _evaluation_request(
        credentials=credentials, presenter_id=presenter_id, operation=operation,
        resource=resource, context=context, idempotency_key=idempotency_key,
        engine_url=engine_url, timeout=timeout)
    if http_request is None:
        return _invalid()
    response = _send(http_request, timeout=timeout, opener=opener)
    if response is None:
        return AuthorizationResult(False, error="verifier_unavailable", message="PortAuth is unreachable")
    return _authorization_result(*response)
