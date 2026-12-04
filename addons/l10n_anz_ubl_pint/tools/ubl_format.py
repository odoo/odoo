"""PINT A-NZ, the Australia and New Zealand specialisation of Peppol International Billing.

* PINT: https://docs.peppol.eu/poac/pint/pint/
* PINT A-NZ: https://docs.peppol.eu/poac/aunz/pint-aunz/
"""
from odoo.tools import float_is_zero

from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CustomerParty,
    SupplierParty,
    TaxCategories,
)

ANZ_TAX_CATEGORIES = {'S', 'E', 'Z', 'G', 'O'}


def is_gst_registered(supplier):
    return supplier.ref_company_ids[:1].l10n_au_is_gst_registered


class PintAnzTaxCategories(TaxCategories):
    """ https://docs.peppol.eu/poac/aunz/pint-aunz/bis/#_tax_category_code

    A business not registered for GST can't issue tax invoices: its taxes are "Outside scope of tax" (O).
    [aligned-ibrp-o-05-aunz] The "Not subject to tax" category has no rate.
    """

    def key(self, ctx, base_line, tax_data, currency):
        key = super().key(ctx, base_line, tax_data, currency)
        if not key:
            return None
        if not is_gst_registered(ctx.supplier):
            key['tax_category_code'] = 'O'
        if key['tax_category_code'] == 'O' and not key['percent']:
            key['percent'] = None
        return key


class PintAnzPartyMixin:
    """ An Australian or New Zealand party is identified by its ABN (0151) or NZBN (0088), else by its
    Peppol endpoint.
    """

    def _legal_entity_nodes(self, ctx, partner):
        nodes = super()._legal_entity_nodes(ctx, partner)
        commercial_partner = partner.commercial_partner_id
        if commercial_partner.country_code not in ('AU', 'NZ'):
            return nodes
        if commercial_partner.has_vat:
            return [{
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {
                    '_text': commercial_partner.vat,
                    'schemeID': '0151' if commercial_partner.country_code == 'AU' else '0088',
                },
            }]
        if identifier_vals := partner._get_preferred_routing_identifier_vals():
            return [{
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': identifier_vals['value'], 'schemeID': identifier_vals['scheme']},
            }]
        return nodes


class PintAnzSupplierParty(PintAnzPartyMixin, SupplierParty):
    pass


class PintAnzCustomerParty(PintAnzPartyMixin, CustomerParty):
    pass


class PintAnzRules(RulePack):
    name = 'PINT A-NZ'

    def check(self, ctx):
        env = ctx.env
        constraints = {}
        tax_total_node = ctx.document_node['cac:TaxTotal'][0]
        gst_registered = is_gst_registered(ctx.supplier)

        if any(
            tax_category_node['cbc:ID']['_text'] not in ANZ_TAX_CATEGORIES
            for tax_subtotal_node in tax_total_node['cac:TaxSubtotal']
            for tax_category_node in tax_subtotal_node['cac:TaxCategory']
        ):
            constraints['anz_vat_category_required'] = env._("You must set a tax category on each taxes of the invoice.\nValid categories are: S, E, Z, G, O")

        # The "Not subject to tax" category has a zero tax amount, in at most one breakdown.
        outside_scope_subtotal_nodes = [
            tax_subtotal_node
            for tax_subtotal_node in tax_total_node['cac:TaxSubtotal']
            if all(tax_category_node['cbc:ID']['_text'] == 'O' for tax_category_node in tax_subtotal_node['cac:TaxCategory'])
        ]
        for tax_subtotal_node in outside_scope_subtotal_nodes:
            if float_is_zero(tax_subtotal_node['cbc:TaxAmount']['_text'], precision_digits=2):
                continue
            if gst_registered:
                constraints['anz_tax_breakdown_amount'] = env._("A tax category of type 'Not subject to tax' must have tax amount set to 0")
            else:
                # The taxes of a supplier not registered for GST are all remapped to 'O' (see
                # PintAnzTaxCategories): explain how to avoid a non-zero tax rather than the rule.
                constraints['anz_non_gst_supplier_tax_scope'] = env._(
                    "Suppliers not registered for GST cannot use taxes that are not zero-rated. Please ensure the tax"
                    " category is set to 'O' (Services outside scope of tax) with a tax amount of 0.",
                )
        if len(outside_scope_subtotal_nodes) > 1 and gst_registered:
            constraints['anz_duplicate_tax_breakdown'] = env._("A tax breakdown of type 'Not subject to tax' should appear at most once in the tax breakdown")

        # [ALIGNED-IBR-001-AUNZ]/[ALIGNED-IBR-002-AUNZ]
        for role, partner in (('supplier', ctx.supplier), ('customer', ctx.customer)):
            scheme = partner._get_preferred_routing_identifier_vals().get('scheme')
            if partner.country_code == 'AU' and scheme != '0151':
                constraints[f'au_{role}_eas_0151'] = env._("The Peppol EAS must be set to ABN (0151) if the partner country is Australia.")
            elif partner.country_code == 'NZ' and scheme != '0088':
                constraints[f'nz_{role}_eas_0088'] = env._("The Peppol EAS must be set to EAN (0088) if the partner country is New Zealand.")
        return constraints


PINT_ANZ = EN16931_UBL.derive(
    code='pint_anz',
    customization_ids={'billing': 'urn:peppol:pint:billing-1@aunz-1'},
    profile_ids={'billing': 'urn:peppol:bis:billing', 'selfbilling': 'urn:peppol:bis:billing'},
    sections={
        'supplier_party': PintAnzSupplierParty(),
        'customer_party': PintAnzCustomerParty(),
        'tax_category': PintAnzTaxCategories(),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES, PintAnzRules()),
)
