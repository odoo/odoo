"""SG Peppol BIS Billing 3.0: https://www.peppolguide.sg/billing/bis/"""
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import PEPPOL_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    LinesWithoutDiscountReason,
    NoTaxCurrencyCode,
    PaymentMeans,
    TaxCategories,
    TaxTotal,
)


class SgTaxCategories(TaxCategories):
    """ GST category codes, without exemption reason: https://www.peppolguide.sg/billing/bis/#_gst_category_codes """

    def key(self, ctx, base_line, tax_data, currency):
        key = super().key(ctx, base_line, tax_data, currency)
        if not key:
            return None
        key['tax_exemption_reason'] = None
        key['tax_exemption_reason_code'] = None
        key['tax_category_code'] = 'ZR' if not tax_data or not tax_data['tax'].amount else 'SR'
        return key


class SgPaymentMeans(PaymentMeans):
    """ https://www.peppolguide.sg/billing/bis/#_payment_means_information """

    def build(self, ctx):
        super().build(ctx)
        ctx.document_node['cac:PaymentMeans'][0]['cbc:PaymentMeansCode'] = {'_text': 54, 'name': 'Credit Card'}


SG_BIS = EN16931_UBL.derive(
    code='ubl_sg',
    customization_ids={
        'billing': 'urn:cen.eu:en16931:2017#conformant#urn:fdc:peppol.eu:2017:poacc:billing:international:sg:3.0',
    },
    sections={
        'tax_currency_code': NoTaxCurrencyCode(),
        'payment_means': SgPaymentMeans(),
        'lines': LinesWithoutDiscountReason(),
        'tax_category': SgTaxCategories(),
        'tax_total': TaxTotal(tax_currency_total=False),
    },
    rule_packs=(*EN16931_UBL.rule_packs, PEPPOL_RULES),
)
