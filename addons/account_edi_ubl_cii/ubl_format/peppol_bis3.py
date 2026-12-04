"""Peppol BIS Billing 3.0: https://docs.peppol.eu/poacc/billing/3.0/bis/"""
from odoo.addons.account_edi_ubl_cii.ubl_format.country_rules import (
    NL_RULES,
    NO_RULES,
    NlBillingReference,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import EN16931_UBL

BIS3 = EN16931_UBL.derive(
    code='ubl_bis3',
    customization_ids={
        'billing': 'urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0',
        'selfbilling': 'urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:selfbilling:3.0',
    },
    sections={
        'billing_reference': NlBillingReference(),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES, NL_RULES, NO_RULES),
)
