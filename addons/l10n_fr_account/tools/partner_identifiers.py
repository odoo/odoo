import re

from stdnum.exceptions import InvalidFormat

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

FR_IDSP_RE = re.compile(r'[A-Z0-9]{9}')

FR_VAT_TERRITORIES = ['FR', 'GP', 'MQ', 'GF', 'RE', 'YT']


def fr_idsp_validate(value):
    value = value.upper().replace(' ', '')
    if not FR_IDSP_RE.fullmatch(value):
        raise InvalidFormat()
    return value


FR_ADDITIONAL_IDENTIFIERS_METADATA = {
    'FR_IDSP': {
        'label': _lt('IDSP'),
        'help': _lt('Identifiant spécifique.'),
        'placeholder': 'A1B2C3D4E',
        'validation_function': fr_idsp_validate,
    },
}
