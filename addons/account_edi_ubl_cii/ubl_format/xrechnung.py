"""XRechnung 3.0 (KoSIT): https://xeinkauf.de/xrechnung/

Rules: https://github.com/itplr-kosit/xrechnung-schematron (BR-DE-*).
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import RulePack
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    BuyerReference,
    CustomerParty,
    Lines,
    NoTaxCurrencyCode,
    SupplierParty,
    TaxTotal,
)


class LeitwegBuyerReference(BuyerReference):
    """ [BR-DE-15] The buyer reference (BT-10) is mandatory: the Leitweg-ID for B2G invoices. """

    def build(self, ctx):
        super().build(ctx)
        node = ctx.document_node['cbc:BuyerReference']
        customer = ctx.customer.commercial_partner_id
        if customer.routing_scheme == '0204':
            node['_text'] = customer.routing_endpoint
        if not node['_text']:
            node['_text'] = 'N/A'


class XRechnungPartyMixin:
    """ Parties of an XRechnung, for the supplier and the customer alike. """

    def _endpoint_node(self, ctx, partner):
        # Without a Peppol identifier, the electronic address (BT-34, BT-49) is the email address.
        node = super()._endpoint_node(ctx, partner)
        if not node['_text'] and partner.email:
            node = {'_text': partner.email, 'schemeID': 'EM'}
        return node

    def _tax_scheme_nodes(self, ctx, partner):
        # Without a VAT identifier, the scheme of the Peppol identifier.
        nodes = super()._tax_scheme_nodes(ctx, partner)
        if not nodes and (identifier_vals := partner.commercial_partner_id._get_preferred_routing_identifier_vals()):
            nodes.append({
                'cbc:CompanyID': {'_text': None},
                'cac:TaxScheme': {'cbc:ID': {'_text': identifier_vals['scheme']}},
            })
        return nodes


class XRechnungSupplierParty(XRechnungPartyMixin, SupplierParty):
    pass


class XRechnungCustomerParty(XRechnungPartyMixin, CustomerParty):
    pass


class XRechnungLines(Lines):

    def _discount_node(self, ctx, discount_values):
        # The line discount is only its amount: no reason text, percentage or base amount.
        node = super()._discount_node(ctx, discount_values)
        node['cbc:AllowanceChargeReason'] = None
        node['cbc:MultiplierFactorNumeric'] = None
        node['cbc:BaseAmount'] = None
        return node


class DeRules(RulePack):
    name = 'BR-DE'

    def check(self, ctx):
        builder = ctx.builder
        # TODO: [BR-DE-5] also requires the seller contact name.
        return {
            # [BR-DE-6] Seller contact telephone number.
            'bis3_de_supplier_telephone_required': builder._check_required_fields(ctx.supplier, ['phone']),
            # [BR-DE-7] Seller contact email address.
            'bis3_de_supplier_electronic_mail_required': builder._check_required_fields(ctx.supplier, 'email'),
        }


XRECHNUNG = EN16931_UBL.derive(
    code='xrechnung',
    customization_ids={
        'billing': 'urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0',
    },
    sections={
        'buyer_reference': LeitwegBuyerReference(),
        'supplier_party': XRechnungSupplierParty(),
        'customer_party': XRechnungCustomerParty(),
        'lines': XRechnungLines(),
        'tax_currency_code': NoTaxCurrencyCode(),
        'tax_total': TaxTotal(tax_currency_total=False),
    },
    # Exchanged on Peppol, without the national rules of BIS 3.0.
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES, DeRules()),
)
