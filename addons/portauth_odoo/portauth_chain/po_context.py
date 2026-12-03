"""Bounded, unverified profile projection and PO price arithmetic.

Projection supplies inputs to the verifier, never an authorization decision.
The complete original chain must still be verified by PortAuth before writing.
This module deliberately uses only the standard library (also inside Odoo).
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


BILL_ID = re.compile(r"[1-9][0-9]{0,17}")


class ProfileError(ValueError):
    """A credential cannot supply an unambiguous PO authorization baseline."""


def number(value: object, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileError("invalid numeric input")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ProfileError("invalid numeric input") from None
    if not math.isfinite(result) or result < 0 or (positive and result == 0):
        raise ProfileError("invalid numeric input")
    return result


@dataclass(frozen=True)
class Baseline:
    po_id: str
    line_id: str
    original_price: float
    currency: str


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProfileError("duplicate JSON member")
        result[key] = value
    return result


def _claims(token: str) -> dict:
    """Decode a token's payload without verifying it; raises ProfileError on any malformation."""
    try:
        if not isinstance(token, str) or len(token) > 32768:
            raise ProfileError("invalid token")
        parts = token.split(".")
        if len(parts) != 3 or not all(parts):
            raise ProfileError("invalid token")
        payload = parts[1]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", payload):
            raise ProfileError("invalid payload")
        raw = base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True)
        claims = json.loads(raw, object_pairs_hook=_unique_object)
        constraints = claims["constraints"]
        if not isinstance(constraints, list) or any(not isinstance(c, dict) for c in constraints):
            raise ProfileError("invalid constraints")
        return claims
    except (KeyError, TypeError, ValueError, UnicodeError, RecursionError, binascii.Error):
        # Credentials and their contents must never leak into an exception.
        raise ProfileError("invalid credential") from None


def _project(token: str) -> Baseline:
    try:
        constraints = _claims(token)["constraints"]

        def constraint(field):
            matches = [c for c in constraints if c.get("field") == "authorizationContext." + field]
            if len(matches) != 1:
                raise ProfileError("missing or ambiguous binding")
            return matches[0]

        def exact(field):
            c = constraint(field)
            value = c.get("pattern")
            if (c.get("type") != "StringPatternConstraint" or c.get("matchType") != "exact"
                    or not isinstance(value, str) or not value.strip() or len(value) > 128):
                raise ProfileError("invalid exact binding")
            return value

        currency = constraint("currency")
        allowed = currency.get("allowed")
        if (currency.get("type") != "EnumeratedListConstraint" or not isinstance(allowed, list)
                or len(allowed) != 1 or not isinstance(allowed[0], str)
                or not re.fullmatch(r"[A-Z]{3}", allowed[0])):
            raise ProfileError("invalid currency binding")
        price = constraint("originalPrice")
        if (price.get("type") != "NumericLimitConstraint" or price.get("operator") != "eq"
                or price.get("currency") != allowed[0]):
            raise ProfileError("invalid original price binding")
        return Baseline(exact("poId"), exact("lineId"), number(price.get("value"), positive=True), allowed[0])
    except (KeyError, TypeError, ValueError, UnicodeError, RecursionError, binascii.Error):
        # Credentials and their contents must never leak into an exception.
        raise ProfileError("missing or malformed PO authorization bindings") from None


def baseline_from_chain(chain: tuple[str, ...] | list[str]) -> Baseline:
    if not isinstance(chain, (tuple, list)) or not chain:
        raise ProfileError("missing credential chain")
    root = _project(chain[0])
    if _project(chain[-1]) != root:
        raise ProfileError("root and leaf authorization bindings differ")
    return root


def bill_binding_from_chain(chain: tuple[str, ...] | list[str]) -> str:
    """The exact bill id the leaf credential is bound to; never an authorization decision."""
    if not isinstance(chain, (tuple, list)) or not chain:
        raise ProfileError("missing credential chain")
    matches = [c for c in _claims(chain[-1])["constraints"] if c.get("field") == "billId"]
    if len(matches) != 1:
        raise ProfileError("missing or ambiguous bill binding")
    binding = matches[0]
    value = binding.get("pattern")
    if (binding.get("type") != "StringPatternConstraint" or binding.get("matchType") != "exact"
            or not isinstance(value, str) or not BILL_ID.fullmatch(value)):
        raise ProfileError("invalid bill binding")
    return value


def price_increase_pct(proposed_price: object, original_price: object) -> float:
    proposed = number(proposed_price)
    original = number(original_price, positive=True)
    try:
        increase = (Decimal(str(proposed)) / Decimal(str(original)) - 1) * 100
        result = float(increase)
    except (InvalidOperation, OverflowError):
        raise ProfileError("invalid price increase") from None
    if not math.isfinite(result):
        raise ProfileError("invalid price increase")
    return result
