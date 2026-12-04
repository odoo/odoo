"""CIUS-RO, the Romanian CIUS of EN 16931 for RO e-Factura (ANAF SPV)."""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import REQUIRED_FIELDS
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CompanyTaxCurrencyCode,
    CustomerParty,
    Delivery,
    Lines,
    Notes,
    SupplierParty,
)

DEFAULT_VAT = '0000000000000'
SECTOR_RO_CODES = ('SECTOR1', 'SECTOR2', 'SECTOR3', 'SECTOR4', 'SECTOR5', 'SECTOR6')


def get_formatted_sector_ro(city: str):
    return city.upper().replace(' ', '')


def has_vat(vat):
    return bool(vat and len(vat) > 1)


def supplier_vat(commercial_partner):
    return commercial_partner.vat or commercial_partner._get_additional_identifier('RO_VAT')


def customer_vat(commercial_partner):
    # SPV checks an identifier without country prefix as a Romanian CUI
    vat = commercial_partner.vat or commercial_partner._get_additional_identifier('RO_VAT')
    country_code = commercial_partner.country_code
    if vat and country_code and country_code != 'RO' and not vat[:2].isalpha():
        return ('EL' if country_code == 'GR' else country_code) + vat
    return vat


def address_node(node, partner):
    """ The county is "<country>-<county code>". In Bucharest (B), the city is the sector: "SECTORX". """
    if not partner.state_id:
        return node
    node['cbc:CountrySubentity']['_text'] = f'{partner.country_code}-{partner.state_id.code}'
    if partner.state_id.code == 'B' and partner.city:
        node['cbc:CityName']['_text'] = get_formatted_sector_ro(partner.city)
    return node


def tax_scheme_nodes(company_id):
    if not company_id:
        return []
    return [{
        'cbc:CompanyID': {'_text': company_id},
        'cac:TaxScheme': {'cbc:ID': {'_text': 'VAT' if company_id[:2].isalpha() else 'NOT_EU_VAT'}},
    }]


def legal_entity_node(commercial_partner, company_id):
    """ The legal registration identifier is the VAT, with its RO prefix, not the bare CUI (RO_EN). """
    return {
        'cbc:RegistrationName': {'_text': commercial_partner.name},
        'cbc:CompanyID': {'_text': company_id, 'schemeID': None},
    }


class RoPartyMixin:

    def _address_node(self, ctx, partner):
        return address_node(super()._address_node(ctx, partner), partner)


class RoSupplierParty(RoPartyMixin, SupplierParty):
    """ The supplier is identified by its VAT, else by its CUI (RO_EN). """

    def _tax_scheme_nodes(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        vat = supplier_vat(commercial_partner)
        return tax_scheme_nodes(vat if has_vat(vat) else commercial_partner._get_additional_identifier('RO_EN'))

    def _national_tax_scheme_nodes(self, ctx, partner):
        return []

    def _legal_entity_nodes(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        vat = supplier_vat(commercial_partner)
        company_id = vat if has_vat(vat) else commercial_partner._get_additional_identifier('RO_EN')
        return [legal_entity_node(commercial_partner, company_id)] if company_id else []


class RoCustomerParty(RoPartyMixin, CustomerParty):
    """ The customer is identified by its VAT, prefixed by its country, else by the default VAT. """

    def _tax_scheme_nodes(self, ctx, partner):
        vat = customer_vat(partner.commercial_partner_id)
        return tax_scheme_nodes(vat if has_vat(vat) else DEFAULT_VAT)

    def _legal_entity_nodes(self, ctx, partner):
        commercial_partner = partner.commercial_partner_id
        vat = customer_vat(commercial_partner)
        return [legal_entity_node(commercial_partner, vat if has_vat(vat) else DEFAULT_VAT)]


class RoDelivery(Delivery):

    def _address_node(self, ctx, partner):
        return address_node(super()._address_node(ctx, partner), partner)


class RoNotes(Notes):
    """ The note has at most 300 characters. """

    def build(self, ctx):
        super().build(ctx)
        node = ctx.document_node['cbc:Note']
        if note := node['_text']:
            node['_text'] = note[:300]


class RoLines(Lines):
    """ The item has its CPV code as only classification, a name of at most 100 characters and a
    description of at most 200.
    """

    def _item_name_description_nodes(self, ctx, base_line):
        nodes = super()._item_name_description_nodes(ctx, base_line)
        if name := nodes['cbc:Name'] and nodes['cbc:Name'].get('_text'):
            nodes['cbc:Name']['_text'] = name[:100]
        if description := nodes['cbc:Description'] and nodes['cbc:Description'].get('_text'):
            nodes['cbc:Description']['_text'] = description[:200]
        return nodes

    def _item_commodity_classification_nodes(self, ctx, base_line):
        return {
            'cbc:ItemClassificationCode': {
                '_text': base_line['product_id'].cpv_code_id.code,
                'listID': 'STI',
            },
        }


class RoRules(RulePack):
    name = 'CIUS-RO'

    def check(self, ctx):
        _ = ctx.env._
        builder = ctx.builder
        constraints = {}

        # The default VAT is only allowed for the customer, not for the supplier.
        supplier = ctx.supplier.commercial_partner_id
        if not has_vat(supplier.vat) and not supplier._get_additional_identifier('RO_EN'):
            constraints['ciusro_supplier_tax_identifier_required'] = _(
                "The following partner doesn't have a VAT nor any other Peppol-routable identifier: %s. "
                "At least one of them is required. ",
                ctx.supplier.display_name,
            )

        for role, partner in (('supplier', ctx.supplier), ('customer', ctx.customer)):
            constraints.update({
                f'ciusro_{role}_city_required': builder._check_required_fields(partner, 'city'),
                f'ciusro_{role}_street_required': builder._check_required_fields(partner, 'street'),
                f'ciusro_{role}_state_id_required': builder._check_required_fields(partner, 'state_id'),
            })
            if (
                partner.country_code == 'RO'
                and partner.state_id.code == 'B'
                and partner.city
                and get_formatted_sector_ro(partner.city) not in SECTOR_RO_CODES
            ):
                constraints[f'ciusro_{role}_invalid_city_name'] = _(
                    "The following partner's city name is invalid: %s. "
                    "If partner's state is București, the city name must be 'SECTORX', "
                    "where X is a number between 1-6.",
                    partner.display_name,
                )
        return constraints


CIUS_RO_ID = 'urn:cen.eu:en16931:2017#compliant#urn:efactura.mfinante.ro:CIUS-RO:1.0.1'

# Only the required fields and the CIUS-RO rules are checked, not the EN 16931 and Peppol ones.
CIUS_RO = EN16931_UBL.derive(
    code='ciusro',
    customization_ids={'billing': CIUS_RO_ID, 'selfbilling': CIUS_RO_ID},
    sections={
        'notes': RoNotes(),
        'tax_currency_code': CompanyTaxCurrencyCode(),
        'supplier_party': RoSupplierParty(),
        'customer_party': RoCustomerParty(),
        'delivery': RoDelivery(),
        'lines': RoLines(),
    },
    rule_packs=(REQUIRED_FIELDS, RoRules()),
)
