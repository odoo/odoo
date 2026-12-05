
from odoo.http import request


def json_response(payload, status=200):
    return request.make_json_response(payload, status=status)


def error_response(code, message, status):
    return json_response({"error": {"code": code, "message": message}}, status=status)


def parse_int(value):
    """Return an int or None -- never raise on user-supplied input."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_bool(value):
    """Return a bool from JSON booleans or common string spellings."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "on")
