import re

from stdnum.exceptions import InvalidFormat

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

MG_STAT_RE = re.compile(r"\d{17}")
SEPARATORS_RE = re.compile(r"[\s.-]")


def mg_stat_validate(value: str) -> str:
    """Normalize and validate a Malagasy statistical number (numéro d'identification statistique): 17 digits, often
    written in groups separated by spaces, which are removed."""
    value = SEPARATORS_RE.sub("", value)
    if not MG_STAT_RE.fullmatch(value):
        raise InvalidFormat
    return value


MG_ADDITIONAL_IDENTIFIERS_METADATA = {
    "MG_STAT": {
        "sequence": 10,
        "label": _lt("STAT"),
        "help": _lt(
            "Malagasy statistical identification number, mandatory on invoices (CPF art. IV-21).",
        ),
        "placeholder": "46101112010000123",
        "display_optional": "show",
        "category": "EN",
        "validation_function": mg_stat_validate,
        "countries": ["MG"],
    },
}
