"""Identities and credential profiles for the buyer procurement chain.

Profiles are JWT claim sets. The signed authorization context (PO, line,
original price, currency) is carried as exact-match typed constraints because
PortAuth drops custom claims; see BASELINE.md.
"""

from __future__ import annotations

import copy
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Sequence
from zoneinfo import ZoneInfo

# PortAuth's compose file names its issuer and engine this way; see BASELINE.md.
BUYER_ISSUER_ID = "http://portauth-issuer:3100"
BUYER_AUDIENCE = "http://portauth-engine:3200"

AGENTS = {
    "coordinator": "agent:buyer-coordinator",
    "procurement": "agent:buyer-procurement",
    "ap": "agent:buyer-ap",
    "payments": "agent:buyer-payments",
}

OPERATIONS = (
    "purchase_order:write_line",
    "vendor_bill:post",
    "vendor_payment:register",
    "vendor_order:submit",
    "vendor_remittance:send",
)
APPROVED_VENDORS = ("V-VENDOR",)
ROOT_AMOUNT_CAP = 12000
CURRENCY = "USD"
PRICE_INCREASE_CAP_PCT = 5
PAYMENT_AMOUNT_CAP = 8000
PAYMENT_JOURNALS = ("BNK1",)
PAYMENT_WINDOW = timedelta(minutes=30)
# Backdate nbf so a verifier whose clock runs slightly behind ours still accepts a fresh credential.
CLOCK_SKEW_SECONDS = 60
EXPIRY_TZ = ZoneInfo("America/Chicago")
EXPIRY_TIME = time(17, 0)
FRIDAY = 4
BILL_ID_PATTERN = re.compile(r"[1-9][0-9]{0,17}")

KNOWN_CONSTRAINT_TYPES = frozenset(
    {
        "NumericLimitConstraint",
        "TemporalWindowConstraint",
        "EnumeratedListConstraint",
        "StringPatternConstraint",
        "CumulativeLimitConstraint",
        "UsageLimitConstraint",
    }
)


@dataclass(frozen=True)
class AuthorizationContext:
    po_id: str
    line_id: str
    original_price: float
    currency: str


DEMO_CONTEXT = AuthorizationContext(po_id="P00001", line_id="1", original_price=1000.0, currency=CURRENCY)


def next_friday_expiry(now: datetime) -> datetime:
    """17:00 Chicago time on the first Friday that is still ahead of `now`."""
    local_now = now.astimezone(EXPIRY_TZ)
    days_ahead = (FRIDAY - local_now.weekday()) % 7
    candidate_day = local_now.date() + timedelta(days=days_ahead)
    candidate = datetime.combine(candidate_day, EXPIRY_TIME, tzinfo=EXPIRY_TZ)
    if candidate <= local_now:
        candidate = datetime.combine(candidate_day + timedelta(days=7), EXPIRY_TIME, tzinfo=EXPIRY_TZ)
    return candidate.astimezone(now.tzinfo)


def authorization_context_constraints(ctx: AuthorizationContext) -> list[dict[str, Any]]:
    return [
        {
            "type": "StringPatternConstraint",
            "field": "authorizationContext.poId",
            "pattern": ctx.po_id,
            "matchType": "exact",
        },
        {
            "type": "StringPatternConstraint",
            "field": "authorizationContext.lineId",
            "pattern": ctx.line_id,
            "matchType": "exact",
        },
        {
            "type": "NumericLimitConstraint",
            "field": "authorizationContext.originalPrice",
            "operator": "eq",
            "value": ctx.original_price,
            "currency": ctx.currency,
        },
        {
            "type": "EnumeratedListConstraint",
            "field": "authorizationContext.currency",
            "allowed": [ctx.currency],
        },
    ]


def new_credential_id() -> str:
    return f"urn:uuid:{uuid.uuid4()}"


def root_claims(ctx: AuthorizationContext, now: datetime) -> dict[str, Any]:
    issued_at = int(now.timestamp())
    return {
        "iss": BUYER_ISSUER_ID,
        "sub": AGENTS["coordinator"],
        "aud": BUYER_AUDIENCE,
        "jti": new_credential_id(),
        "permissions": list(OPERATIONS),
        "constraints": [
            {"type": "EnumeratedListConstraint", "field": "vendorRef", "allowed": list(APPROVED_VENDORS)},
            {
                "type": "NumericLimitConstraint",
                "field": "amount",
                "operator": "lte",
                "value": ROOT_AMOUNT_CAP,
                "currency": CURRENCY,
            },
            *authorization_context_constraints(ctx),
        ],
        "iat": issued_at,
        "nbf": issued_at - CLOCK_SKEW_SECONDS,
        "exp": int(next_friday_expiry(now).timestamp()),
    }


def delegate(
    parent: dict[str, Any],
    child_agent: str,
    permissions: Sequence[str],
    constraints: list[dict[str, Any]],
    now: datetime,
    exp: int | None = None,
) -> dict[str, Any]:
    """Claims for a credential `parent["sub"]` signs for `child_agent`, never outliving the parent."""
    issued_at = int(now.timestamp())
    return {
        "iss": parent["sub"],
        "sub": child_agent,
        "aud": parent["aud"],
        "jti": new_credential_id(),
        "delegatedFrom": parent["jti"],
        "permissions": list(permissions),
        "constraints": copy.deepcopy(constraints),
        "iat": issued_at,
        "nbf": issued_at - CLOCK_SKEW_SECONDS,
        "exp": min(exp if exp is not None else parent["exp"], parent["exp"]),
    }


def _replace(constraints: list[dict[str, Any]], field: str, **changes: Any) -> list[dict[str, Any]]:
    return [dict(c, **changes) if c.get("field") == field else c for c in constraints]


def d1_claims(root: dict[str, Any], now: datetime, *, product_id: str | int | None = None) -> dict[str, Any]:
    """Coordinator → Procurement: root authority plus a 5% price cap and optional exact product binding."""
    constraints = [
        *root["constraints"],
        {"type": "NumericLimitConstraint", "field": "priceIncreasePct", "operator": "lte", "value": PRICE_INCREASE_CAP_PCT},
    ]
    if product_id is not None:
        if isinstance(product_id, bool) or not str(product_id).isdigit() or int(product_id) <= 0:
            raise ValueError("product_id must be a positive Odoo product ID")
        constraints.append({"type": "StringPatternConstraint", "field": "productId",
                           "matchType": "exact", "pattern": str(product_id)})
    return delegate(root, AGENTS["procurement"], root["permissions"], constraints, now)


def d2_claims(d1: dict[str, Any], now: datetime, *, bill_id: str | None = None) -> dict[str, Any]:
    """Procurement → Accounts Payable: may no longer change the PO; optionally bound to one bill."""
    permissions = ["vendor_bill:post", "vendor_payment:register", "vendor_remittance:send"]
    constraints = list(d1["constraints"])
    if bill_id is not None:
        if not isinstance(bill_id, str) or not BILL_ID_PATTERN.fullmatch(bill_id):
            raise ValueError("bill_id must be a positive decimal string")
        constraints.append(
            {"type": "StringPatternConstraint", "field": "billId", "matchType": "exact", "pattern": bill_id}
        )
    return delegate(d1, AGENTS["ap"], permissions, constraints, now)


def d3_claims(d2: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Accounts Payable → Payments: pay up to $8,000 from approved journals within 30 minutes."""
    permissions = ["vendor_payment:register", "vendor_remittance:send"]
    constraints = _replace(d2["constraints"], "amount", value=PAYMENT_AMOUNT_CAP)
    constraints.append({"type": "EnumeratedListConstraint", "field": "journalCode", "allowed": list(PAYMENT_JOURNALS)})
    window_end = int((now + PAYMENT_WINDOW).timestamp())
    return delegate(d2, AGENTS["payments"], permissions, constraints, now, exp=window_end)


def request_context(ctx: AuthorizationContext, action: str, **fields: Any) -> dict[str, Any]:
    """The context a protected method sends with every action under this chain."""
    return {
        "action": action,
        "resource": f"/purchase-orders/{ctx.po_id}/lines/{ctx.line_id}",
        "authorizationContext": {
            "poId": ctx.po_id,
            "lineId": ctx.line_id,
            "originalPrice": ctx.original_price,
            "currency": ctx.currency,
        },
        **fields,
    }
