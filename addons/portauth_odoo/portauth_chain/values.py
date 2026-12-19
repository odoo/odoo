"""Validation for portable business identifiers and monetary values."""
from decimal import Decimal
import re


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
        raise ValueError("invalid reference")
    return value


def money(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value):
        raise ValueError("invalid monetary value")
    return Decimal(value)


def supplier_request(action, binding):
    """Build the portable supplier request from trusted runtime bindings."""
    if action not in {"accept", "remit"}:
        raise ValueError("unknown supplier action")
    body = dict(namespace=binding["namespace"], po_ref=binding["po_ref"],
                line_id=str(binding["line_id"]), offer_id=binding["brenner_offer_id"])
    if action == "remit":
        body.update(payment_ref=binding["brenner_payment_ref"], bill_ref=binding["brenner_bill_ref"])
    for value in body.values():
        identifier(value)
    return body
