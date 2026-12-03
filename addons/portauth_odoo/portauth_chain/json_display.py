"""Safe human-readable rendering for JSON evidence fields."""

from __future__ import annotations

import json
from typing import Any


def pretty_json(value: Any) -> str:
    """Return indented JSON without changing or rejecting legacy evidence."""
    if value is None or value == "":
        return ""
    parsed = value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            return value
    try:
        return json.dumps(parsed, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return str(value)
