"""Encoding of the `X-PortAuth-Chain` request header: base64url (no padding) of a JSON array of JWTs."""

from __future__ import annotations

import base64
import binascii
import json
import re

MAX_CHAIN_HEADER_BYTES = 32 * 1024
_BASE64URL = re.compile(r"^[A-Za-z0-9_-]*$")


def encode_chain(credentials: list[str]) -> str:
    raw = json.dumps(credentials, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode_chain(value: str) -> list[str]:
    if not _BASE64URL.match(value):
        raise ValueError("chain header is not base64url")
    try:
        decoded = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("chain header is not base64url-encoded JSON") from exc
    if not isinstance(decoded, list) or not all(isinstance(item, str) for item in decoded):
        raise ValueError("chain header must encode a JSON array of credential strings")
    return decoded
