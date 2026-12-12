UNITS = 'uom.product_uom_unit'

# Aliases per UoM XML id: Polish abbreviations/names and UN/ECE Recommendation 20 codes.
_EXACT_UOMS = {
    UNITS: ['szt', 'sztuka', 'sztuki', 'c62', 'h87', 'ea'],
    'uom.product_uom_kgm': ['kg', 'kilogram', 'kgm'],
    'uom.product_uom_gram': ['g', 'gram', 'grm'],
    'uom.product_uom_ton': ['t', 'tona', 'tne'],
    'uom.product_uom_litre': ['l', 'ltr', 'litr'],
    'uom.product_uom_milliliter': ['ml', 'mlt'],
    'uom.product_uom_meter': ['m', 'mb', 'metr', 'mtr'],
    'uom.product_uom_cm': ['cm', 'cmt'],
    'uom.product_uom_millimeter': ['mm', 'mmt'],
    'uom.product_uom_km': ['km', 'kmt'],
    'uom.product_uom_square_meter': ['m2', 'mtk'],
    'uom.product_uom_cubic_meter': ['m3', 'mtq'],
    'uom.product_uom_hour': ['godz', 'h', 'godzina', 'hur'],
    'uom.product_uom_day': ['dzień', 'doba', 'day'],
    'uom.product_uom_minute': ['min'],
    'uom.product_uom_kwh': ['kwh'],
}

# Recognized values that Odoo can only represent as Units: the original P_8A must be kept in the line description.
_APPROXIMATE_UNITS = [
    'mies', 'mc', 'miesiąc', 'mon', 'mwh',
    'usł', 'usługa', 'ryczałt', 'e48',
    'kpl', 'komplet', 'set',
    'para', 'pr',
    'op', 'opak', 'opakowanie', 'pk', 'xpk',
]

# normalized P_8A -> (uom XML id, is_exact_match: True if the UoM represents P_8A exactly)
P8A_TO_UOM = {
    **{alias: (xmlid, True) for xmlid, aliases in _EXACT_UOMS.items() for alias in aliases},
    **{alias: (UNITS, False) for alias in _APPROXIMATE_UNITS},
}


# uom XML id -> (next smaller uom XML id, conversion factor)
SMALLER_UOM = {
    'uom.product_uom_km': ('uom.product_uom_meter', 1000),
    'uom.product_uom_ton': ('uom.product_uom_kgm', 1000),
    'uom.product_uom_kgm': ('uom.product_uom_gram', 1000),
    'uom.product_uom_litre': ('uom.product_uom_milliliter', 1000),
    'uom.product_uom_hour': ('uom.product_uom_minute', 60),
}


def normalize_p8a(value):
    value = (value or '').strip().lower().rstrip('.').strip()
    return value.replace('²', '2').replace('³', '3')


def get_uom_xmlid(p8a):
    """ Return (uom XML id, is_exact_match) for a raw P_8A value.

    Unrecognized or empty values map to Units, not an exact match.
    """
    return P8A_TO_UOM.get(normalize_p8a(p8a), (UNITS, False))
