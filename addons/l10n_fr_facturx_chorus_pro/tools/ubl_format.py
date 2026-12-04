"""Peppol BIS Billing 3.0 sent to Chorus Pro, the French public procurement platform.

* Pagero documentation: https://www.pagero.com/onboarding/aife/aife-en#requirements
* Chorus Pro documentation: https://communaute.chorus-pro.gouv.fr/wp-content/uploads/2017/07/Specifications_Externes_Annexe_EDI_V4.22.pdf

The sections and rules only change the document when the customer is behind Chorus Pro: its Peppol
endpoint is the SIRET of Chorus Pro.
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    BuyerReference,
    CustomerParty,
    OrderReference,
    SupplierParty,
)


def is_behind_chorus_pro(ctx):
    return ctx.builder._is_customer_behind_chorus_pro(ctx.customer.commercial_partner_id)


def french_siret(ctx, commercial_partner):
    """ The SIRET of a French partner, None for another partner. """
    if commercial_partner.country_code in ctx.env['res.company']._get_france_country_codes():
        return commercial_partner._get_additional_identifier('FR_SIRET')
    return None


class ChorusProBuyerReference(BuyerReference):
    """ Pagero: the 'Service Code' is the buyer reference. """

    def build(self, ctx):
        super().build(ctx)
        if is_behind_chorus_pro(ctx) and ctx.invoice.buyer_reference:
            ctx.document_node['cbc:BuyerReference'] = {'_text': ctx.invoice.buyer_reference}


class ChorusProOrderReference(OrderReference):
    """ Pagero: the 'Commitment Number' is the purchase order reference. """

    def build(self, ctx):
        super().build(ctx)
        if is_behind_chorus_pro(ctx) and ctx.invoice.purchase_order_reference:
            ctx.document_node['cac:OrderReference'] = {
                'cbc:ID': {'_text': ctx.invoice.purchase_order_reference},
            }


class ChorusProPartyMixin:
    """ Pagero: the SIRET of the final customer is its party identification. Chorus Pro: a French
    supplier gives its SIRET, a non-French one its VAT number.
    """

    def _identification_nodes(self, ctx, partner):
        nodes = super()._identification_nodes(ctx, partner)
        if not is_behind_chorus_pro(ctx):
            return nodes
        commercial_partner = partner.commercial_partner_id
        if siret := french_siret(ctx, commercial_partner):
            return [{'cbc:ID': {'_text': siret, 'schemeID': '0009'}}]
        if commercial_partner.vat:
            return [{'cbc:ID': {'_text': commercial_partner.vat, 'schemeID': None}}]
        return []

    def _legal_entity_nodes(self, ctx, partner):
        nodes = super()._legal_entity_nodes(ctx, partner)
        if not is_behind_chorus_pro(ctx):
            return nodes
        commercial_partner = partner.commercial_partner_id
        if siret := french_siret(ctx, commercial_partner):
            return [{
                'cbc:RegistrationName': {'_text': commercial_partner.name},
                'cbc:CompanyID': {'_text': siret, 'schemeID': '0009'},
            }]
        return nodes


class ChorusProSupplierParty(ChorusProPartyMixin, SupplierParty):
    pass


class ChorusProCustomerParty(ChorusProPartyMixin, CustomerParty):
    pass


class ChorusProRules(RulePack):
    name = 'Chorus Pro'

    def applies(self, ctx):
        return is_behind_chorus_pro(ctx)

    def check(self, ctx):
        customer, supplier = ctx.customer.commercial_partner_id, ctx.supplier
        france_country_codes = ctx.env['res.company']._get_france_country_codes()
        constraints = {}
        if not customer._get_additional_identifier('FR_SIRET'):
            constraints['chorus_customer'] = ctx.env._("The Company Registry (Siret) of the final recipient is mandatory for the customer when invoicing through Chorus Pro.")
        if supplier.country_code in france_country_codes and not supplier._get_additional_identifier('FR_SIRET'):
            constraints['chorus_supplier_fr'] = ctx.env._("The Company Registry (Siret) is mandatory for french suppliers when invoicing through Chorus Pro.")
        if supplier.country_code not in france_country_codes and not supplier.vat:
            constraints['chorus_supplier_not_fr'] = ctx.env._("The VAT is mandatory for non-french suppliers when invoicing through Chorus Pro.")
        return constraints


CHORUS_PRO_SECTIONS = {
    'buyer_reference': ChorusProBuyerReference(),
    'order_reference': ChorusProOrderReference(),
    'supplier_party': ChorusProSupplierParty(),
    'customer_party': ChorusProCustomerParty(),
}
CHORUS_PRO_RULES = ChorusProRules()
