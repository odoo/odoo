"""Bounded client for human-administered PortAuth credential lifecycle actions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from http.client import HTTPException
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class CredentialAdminError(RuntimeError):
    """A safe, user-facing credential administration failure."""


def _endpoint(base_url: str, path: str) -> str:
    parts = urlsplit(base_url)
    if (parts.scheme not in {"http", "https"} or not parts.netloc or parts.username
            or parts.password or parts.query or parts.fragment or parts.path not in {"", "/"}):
        raise CredentialAdminError("The configured credential issuer URL is invalid.")
    return base_url.rstrip("/") + path


def _post(base_url: str, path: str, payload: dict[str, Any], *, admin_key: str | None,
          opener: Callable[..., Any] = urlopen, timeout: float = 5.0) -> tuple[int, dict[str, Any]]:
    headers = {"Content-Type": "application/json"}
    if admin_key:
        headers["Authorization"] = "Bearer " + admin_key
    request = Request(_endpoint(base_url, path), data=json.dumps(payload, allow_nan=False).encode(),
                      headers=headers, method="POST")
    try:
        with opener(request, timeout=timeout) as response:
            status = response.status
            raw = response.read(131073)
    except HTTPError as exc:
        try:
            status, raw = exc.code, exc.read(131073)
        except (OSError, TimeoutError, HTTPException):
            raise CredentialAdminError("The credential issuer returned an unreadable error.") from None
        finally:
            exc.close()
    except (URLError, OSError, TimeoutError, HTTPException):
        raise CredentialAdminError("The credential issuer is unavailable; no lifecycle change was confirmed.") from None
    if len(raw) > 131072:
        raise CredentialAdminError("The credential issuer response exceeded the size limit.")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise CredentialAdminError("The credential issuer returned invalid JSON.") from None
    if not isinstance(body, dict):
        raise CredentialAdminError("The credential issuer returned an invalid response.")
    return status, body


def issue_credential(base_url: str, admin_key: str, *, agent_id: str, audience: str | list[str],
                     permissions: list[str], constraints: list[dict[str, Any]],
                     valid_until: datetime, opener: Callable[..., Any] = urlopen) -> dict[str, Any]:
    if isinstance(audience, str):
        audience_value = audience.strip()
        valid_audience = bool(audience_value)
    elif isinstance(audience, list):
        audience_value = [item.strip() for item in audience if isinstance(item, str)]
        valid_audience = (len(audience_value) == len(audience) and bool(audience_value)
                          and len(audience_value) == len(set(audience_value)))
    else:
        audience_value, valid_audience = audience, False
    if (not admin_key or not isinstance(agent_id, str) or not agent_id.strip()
            or not valid_audience
            or not permissions or any(not isinstance(item, str) or not item.strip() for item in permissions)
            or any(not isinstance(item, dict) for item in constraints)
            or not isinstance(valid_until, datetime)):
        raise CredentialAdminError("The credential grant is incomplete.")
    if valid_until.tzinfo is None:
        valid_until = valid_until.replace(tzinfo=timezone.utc)
    status, body = _post(base_url, "/credentials/issue", {
        "agentId": agent_id.strip(), "audience": audience_value,
        "permissions": permissions, "constraints": constraints,
        "validUntil": valid_until.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }, admin_key=admin_key, opener=opener)
    required = ("credentialId", "credential", "issuerId", "validFrom", "validUntil")
    if status != 201 or any(not isinstance(body.get(key), str) or not body[key] for key in required):
        raise CredentialAdminError("The credential issuer refused the grant.")
    return body


def revoke_credential(base_url: str, admin_key: str, credential_id: str, reason: str,
                      opener: Callable[..., Any] = urlopen) -> dict[str, Any]:
    if not admin_key or not credential_id:
        raise CredentialAdminError("The credential revocation is incomplete.")
    status, body = _post(base_url, "/credentials/revoke",
                         {"credentialId": credential_id, "reason": reason or "Revoked by Odoo administrator"},
                         admin_key=admin_key, opener=opener)
    if status != 200 or body.get("credentialId") != credential_id or body.get("revoked") is not True:
        raise CredentialAdminError("The credential issuer did not confirm revocation.")
    return body


def introspect_credential(base_url: str, credential_id: str,
                          opener: Callable[..., Any] = urlopen) -> dict[str, Any]:
    status, body = _post(base_url, "/credentials/introspect", {"credentialId": credential_id},
                         admin_key=None, opener=opener)
    if status != 200 or type(body.get("active")) is not bool:
        raise CredentialAdminError("The credential issuer did not return valid status information.")
    return body
