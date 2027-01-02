import re

from stdnum.exceptions import InvalidFormat

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


def mg_stat_validate(value):
    """Return the Malagasy statistical number (STAT) without separators. It has 17 digits."""
    value = re.sub(r'[\s.-]', '', value)
    if not re.fullmatch(r'\d{17}', value):
        raise InvalidFormat
    return value


MG_ADDITIONAL_IDENTIFIERS_METADATA = {
    'MG_STAT': {
        'sequence': 10,
        'label': _lt("STAT"),
        'help': _lt("Malagasy statistical identification number, mandatory on invoices."),
        'placeholder': '46101112010000123',
        'display_optional': 'show',
        'category': 'EN',
        'validation_function': mg_stat_validate,
        'countries': ['MG'],
    },
}
