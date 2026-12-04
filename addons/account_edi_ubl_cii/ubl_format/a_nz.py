"""A-NZ Peppol BIS Billing 3.0: https://github.com/A-NZ-PEPPOL/A-NZ-PEPPOL-BIS-3.0/tree/master/Specifications"""
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    LinesWithoutDiscountReason,
    NoTaxCurrencyCode,
    TaxTotal,
)

A_NZ = EN16931_UBL.derive(
    code='ubl_a_nz',
    customization_ids={
        'billing': 'urn:cen.eu:en16931:2017#conformant#urn:fdc:peppol.eu:2017:poacc:billing:international:aunz:3.0',
    },
    sections={
        'tax_currency_code': NoTaxCurrencyCode(),
        'lines': LinesWithoutDiscountReason(),
        'tax_total': TaxTotal(tax_currency_total=False),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES),
)
