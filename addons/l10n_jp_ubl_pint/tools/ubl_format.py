"""PINT JP, the Japanese specialisation of Peppol International Billing.

* PINT: https://docs.peppol.eu/poac/pint/pint/
* PINT JP: https://docs.peppol.eu/poac/jp/pint-jp
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Excluding
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import EN16931_RULES, PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CustomerParty,
    InvoicePeriod,
    SupplierParty,
    TaxTotal,
)


class PintJpTaxTotal(TaxTotal):
    """ The tax totals of PINT JP:
    * the withholding taxes have their WithholdingTaxTotal;
    * in multi-currency, the TaxTotal in the accounting currency has its subtotals, with their rate;
    * no default exemption reason.
    """

    def grouping_keys(self, ctx, base_line, tax_data, currency):
        tax_category_key = ctx.section('tax_category').key(ctx, base_line, tax_data, currency)
        if not tax_category_key:
            return {'tax_category_key': None, 'tax_subtotal_key': None, 'tax_total_key': None}
        return {
            'tax_category_key': tax_category_key,
            'tax_subtotal_key': {
                'currency': tax_category_key['currency'],
                'is_withholding': tax_category_key['is_withholding'],
                'tax_category_code': tax_category_key['tax_category_code'],
                'scheme_id': tax_category_key['scheme_id'],
                'percent': tax_category_key['percent'],
            },
            'tax_total_key': {
                'is_withholding': tax_category_key['is_withholding'],
                'currency': currency,
            },
        }

    def _tax_subtotal_node(self, ctx, tax_subtotal):
        node = super()._tax_subtotal_node(ctx, tax_subtotal)
        company_currency = ctx.company.currency_id
        if ctx.currency != company_currency and tax_subtotal['currency'] == company_currency:
            node['cbc:Percent']['_text'] = tax_subtotal['percent']
        return node


class PintJpInvoicePeriod(InvoicePeriod):
    """ [aligned-ibrp-052] An invoice has an invoice period (ibg-14) or an invoice line period (ibg-26). """

    def build(self, ctx):
        super().build(ctx)
        node = ctx.document_node['cac:InvoicePeriod']
        if ctx.invoice and not node:
            node.update({
                'cbc:StartDate': {'_text': ctx.invoice.invoice_date},
                'cbc:EndDate': {'_text': ctx.invoice.invoice_date},
            })


class PintJpPartyMixin:
    """ The legal entity identifier is optional, from the ISO/IEC 6523 list: none for a Japanese party. """

    def _legal_entity_nodes(self, ctx, partner):
        nodes = super()._legal_entity_nodes(ctx, partner)
        if partner.commercial_partner_id.country_code == 'JP':
            for node in nodes:
                node['cbc:CompanyID'] = None
        return nodes


class PintJpSupplierParty(PintJpPartyMixin, SupplierParty):
    pass


class PintJpCustomerParty(PintJpPartyMixin, CustomerParty):
    pass


PINT_JP = EN16931_UBL.derive(
    code='pint_jp',
    customization_ids={'billing': 'urn:peppol:pint:billing-1@jp-1'},
    profile_ids={'billing': 'urn:peppol:bis:billing', 'selfbilling': 'urn:peppol:bis:billing'},
    sections={
        'invoice_period': PintJpInvoicePeriod(),
        'supplier_party': PintJpSupplierParty(),
        'customer_party': PintJpCustomerParty(),
        'tax_total': PintJpTaxTotal(),
    },
    rule_packs=tuple(
        Excluding(rule_pack, 'cen_en16931_supplier_vat_country_code', 'cen_en16931_customer_vat_country_code')
        if rule_pack is EN16931_RULES else rule_pack
        for rule_pack in (*EN16931_UBL.rule_packs, PEPPOL_RULES)
    ),
)
