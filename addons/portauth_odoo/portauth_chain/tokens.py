"""ES256 JWT signing for credentials minted outside the PortAuth issuer."""

from __future__ import annotations

import json
from typing import Any

import jwt
from jwt.algorithms import ECAlgorithm


def sign(claims: dict[str, Any], private_jwk: dict[str, Any]) -> str:
    key = ECAlgorithm.from_jwk(json.dumps(private_jwk))
    return jwt.encode(
        claims,
        key,
        algorithm="ES256",
        headers={"typ": "JWT", "kid": private_jwk["kid"]},
    )


def decode_unverified(token: str) -> dict[str, Any]:
    return jwt.decode(token, options={"verify_signature": False})
