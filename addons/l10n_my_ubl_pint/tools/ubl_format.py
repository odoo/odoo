"""PINT MY, the Malaysian specialisation of Peppol International Billing.

* PINT: https://docs.peppol.eu/poac/pint/pint/
* PINT MY: https://docs.peppol.eu/poac/my/pint-my
"""
from odoo.addons.account_edi_ubl_cii.ubl_format import reading
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Excluding
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import (
    EN16931_RULES,
    PEPPOL_RULES,
    REQUIRED_FIELDS,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CustomerParty,
    SupplierParty,
    TaxCategories,
    TaxTotal,
)


class PintMyTaxCategories(TaxCategories):
    """ Sales and service tax categories.

    In Malaysia, the tax on goods is paid by the manufacturer: invoicing without tax is common, a line
    without tax has no tax category. A business not registered for SST (sales and service tax) can't
    charge it: its taxes are "Outside scope of tax" (O). Tourism tax (TTx) is not supported.
    """

    def key(self, ctx, base_line, tax_data, currency):
        if not tax_data:
            return None
        key = super().key(ctx, base_line, tax_data, currency)
        if not key:
            return None
        if not ctx.supplier.sst_registration_number:
            key['tax_category_code'] = 'O'
        elif tax_data['tax'].amount != 0:
            key['tax_category_code'] = 'T'
        else:
            key['tax_category_code'] = 'E'
        return key


class PintMyTaxTotal(TaxTotal):
    """ The TaxTotal is mandatory, even without any tax. """

    def build(self, ctx):
        super().build(ctx)
        nodes = ctx.document_node['cac:TaxTotal']
        if not nodes:
            nodes.append(self._tax_total_node(ctx, {'currency': ctx.currency, 'amount': 0.0, 'subtotals': {}}))


class PintMyPartyMixin:
    """ A Malaysian party gives its SST registration number ('NA' without) as tax scheme. """

    def _tax_scheme_nodes(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        if commercial_partner.country_code != 'MY':
            return super()._tax_scheme_nodes(ctx, partner)
        return [{
            'cbc:CompanyID': {'_text': commercial_partner.sst_registration_number or 'NA'},
            'cac:TaxScheme': {'cbc:ID': {'_text': 'NOT_EU_VAT'}},
        }]


class PintMySupplierParty(PintMyPartyMixin, SupplierParty):
    """ A Malaysian supplier also gives its TIN ('NA' without) under the GST scheme. """

    def _national_tax_scheme_nodes(self, ctx, partner):
        nodes = super()._national_tax_scheme_nodes(ctx, partner)
        commercial_partner = partner.commercial_partner_id
        if commercial_partner.country_code == 'MY':
            nodes.append({
                'cbc:CompanyID': {'_text': commercial_partner.vat or 'NA'},
                'cac:TaxScheme': {'cbc:ID': {'_text': 'GST'}},
            })
        return nodes


class PintMyCustomerParty(PintMyPartyMixin, CustomerParty):
    pass


# Invoicing without tax is common: no rule requiring a tax on each line.
_WITHOUT_TAX_ON_LINE = {
    REQUIRED_FIELDS: ('tax_on_line',),
    EN16931_RULES: ('cen_en16931_tax_line',),
}

class PintMyCustomerReader(reading.CustomerParty):
    """ The tax identifier of the partner is the one of its legal entity, before its tax scheme. """

    def read(self, ictx):
        super().read(ictx)
        party_legal_entity_node = ictx.tree.find(f"./{{*}}{self._party_tag(ictx)}/{{*}}Party/{{*}}PartyLegalEntity")
        if party_legal_entity_node is None:
            return
        ictx.values['customer_values']['vat'] = party_legal_entity_node.findtext("./{*}CompanyID")


PINT_MY = EN16931_UBL.derive(
    code='pint_my',
    customization_ids={'billing': 'urn:peppol:pint:billing-1@my-1'},
    profile_ids={'billing': 'urn:peppol:bis:billing', 'selfbilling': 'urn:peppol:bis:billing'},
    sections={
        'supplier_party': PintMySupplierParty(),
        'customer_party': PintMyCustomerParty(),
        'tax_category': PintMyTaxCategories(),
        'tax_total': PintMyTaxTotal(),
    },
    rule_packs=tuple(
        Excluding(rule_pack, *_WITHOUT_TAX_ON_LINE[rule_pack]) if rule_pack in _WITHOUT_TAX_ON_LINE else rule_pack
        for rule_pack in (*EN16931_UBL.rule_packs, PEPPOL_RULES)
    ),
    readers={'customer': PintMyCustomerReader()},
)
