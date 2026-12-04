"""SI-UBL 2.0 (NLCIUS): https://github.com/peppolautoriteit-nl/validation (BR-NL-*).

Not Peppol BIS 3.0: its CustomizationID differs, so it's a format of its own. It shares the NL-R
rules of BIS 3.0 for Dutch suppliers.
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.country_rules import (
    NL_RULES,
    NlBillingReference,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CustomerParty,
    Lines,
    NoTaxCurrencyCode,
    PaymentMeans,
    SupplierParty,
    TaxCategories,
    TaxTotal,
)


class NlciusTaxCategories(TaxCategories):
    """ [BR-NL-35] The tax exemption reason code is not recommended. """

    def key(self, ctx, base_line, tax_data, currency):
        key = super().key(ctx, base_line, tax_data, currency)
        if key:
            key['tax_exemption_reason_code'] = None
        return key


class NlciusPaymentMeans(PaymentMeans):
    """ [BR-NL-29] The payment means text (PaymentMeansCode/@name) is not recommended. """

    def _payment_means_code_node(self, ctx, code, name):
        return {'_text': code}


class NlciusLines(Lines):

    def _discount_node(self, ctx, discount_values):
        # [BR-NL-32]/[BR-NL-34] The allowance/charge reason code is not recommended.
        node = super()._discount_node(ctx, discount_values)
        node['cbc:AllowanceChargeReasonCode'] = None
        node['cbc:MultiplierFactorNumeric'] = None
        node['cbc:BaseAmount'] = None
        return node


class NlciusSupplierParty(SupplierParty):

    def _identification_nodes(self, ctx, partner):
        # The supplier's Peppol identifier is also its seller identifier (BT-29).
        nodes = super()._identification_nodes(ctx, partner)
        if identifier_vals := partner._get_preferred_routing_identifier_vals():
            nodes.append({'cbc:ID': {'_text': identifier_vals['value'], 'schemeID': None}})
        return nodes


class NlciusCustomerParty(CustomerParty):

    def _identification_nodes(self, ctx, partner):
        # A Dutch buyer is identified (BT-46) by its OIN, else its KVK, else its Peppol identifier.
        nodes = super()._identification_nodes(ctx, partner)
        commercial_partner = partner.commercial_partner_id
        if commercial_partner.country_code != 'NL':
            return nodes

        if oin := commercial_partner._get_additional_identifier('NL_OIN'):
            return [{'cbc:ID': {'_text': oin, 'schemeID': '0190'}}]
        if kvk := commercial_partner._get_additional_identifier('NL_KVK'):
            return [{'cbc:ID': {'_text': kvk, 'schemeID': '0106'}}]
        if identifier_vals := commercial_partner._get_preferred_routing_identifier_vals():
            return [{'cbc:ID': {'_text': identifier_vals['value'], 'schemeID': identifier_vals['scheme']}}]
        return nodes


NLCIUS = EN16931_UBL.derive(
    code='nlcius',
    customization_ids={
        'billing': 'urn:cen.eu:en16931:2017#compliant#urn:fdc:nen.nl:nlcius:v1.0',
    },
    sections={
        'billing_reference': NlBillingReference(),
        'tax_category': NlciusTaxCategories(),
        'payment_means': NlciusPaymentMeans(),
        'supplier_party': NlciusSupplierParty(),
        'customer_party': NlciusCustomerParty(),
        'lines': NlciusLines(),
        # [BR-NL-19] The VAT accounting currency code is not recommended.
        'tax_currency_code': NoTaxCurrencyCode(),
        # [BR-NL-33] A TaxAmount in another currency than the invoice's is not recommended.
        'tax_total': TaxTotal(tax_currency_total=False),
    },
    # Exchanged on Peppol, with the NL-R rules of BIS 3.0.
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES, NL_RULES),
)
