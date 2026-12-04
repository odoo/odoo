"""Peppol International (PINT) Billing, the base of the PINT jurisdictions that are not EN 16931 CIUS.

https://docs.peppol.eu/poac/pint/pint/

PINT_UBL is EN16931_UBL without what EN 16931 and its European use add:
* no length caps on the addresses and item names, no positive net price (BR-27);
* the party tax schemes regardless of the "Not subject to VAT" category (BR-O-03 to BR-O-05);
* no default exemption reason on the "Exempt from VAT" category (BR-E-10);
* the actual delivery date of the invoice only, not the invoice date of an intra-EU supply (BR-IC-11);
* the line discount as only line allowance: the recycling contributions and excises are not reported;
* no DK payment means code nor SEPA direct debit;
* no Studio fields (`x_studio_peppol_*`);
* the PINT rules (IBR) only.
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.rules import IBR_RULES
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    EN16931_UBL,
    CustomerParty,
    Delivery,
    Lines,
    PaymentMeans,
    PintPreparation,
    SupplierParty,
    TaxTotal,
    partner_address_node,
)


class PintPartyMixin:

    def _address_node(self, ctx, partner):
        return partner_address_node(partner, capped=False)

    def _need_tax_scheme_nodes(self, ctx):
        return True


class PintSupplierParty(PintPartyMixin, SupplierParty):
    pass


class PintCustomerParty(PintPartyMixin, CustomerParty):
    pass


class PintDelivery(Delivery):

    def _address_node(self, ctx, partner):
        return partner_address_node(partner, capped=False)

    def _actual_delivery_date(self, ctx):
        return ctx.invoice.delivery_date or None


class PintPaymentMeans(PaymentMeans):

    def _payment_means_code(self, ctx, invoice):
        if invoice.move_type == 'out_invoice':
            return (30, 'credit transfer') if invoice.partner_bank_id else ('ZZZ', 'mutually defined')
        return 57, 'standing agreement'

    def _set_direct_debit(self, ctx, invoice, nodes):
        return


class PintLines(Lines):
    item_name_max_length = None

    def _fixed_tax_nodes(self, ctx, base_line):
        return []

    def _add_optional_nodes(self, ctx, base_line, line_node):
        return


class PintTaxTotal(TaxTotal):

    def _default_exemption_reason(self, ctx):
        return None


PINT_UBL = EN16931_UBL.derive(
    code='pint',
    customization_ids={},
    profile_ids={'billing': 'urn:peppol:bis:billing', 'selfbilling': 'urn:peppol:bis:selfbilling'},
    sections={
        'supplier_party': PintSupplierParty(),
        'customer_party': PintCustomerParty(),
        'delivery': PintDelivery(),
        'payment_means': PintPaymentMeans(),
        'lines': PintLines(),
        'tax_total': PintTaxTotal(),
        'studio_fields': None,
    },
    rule_packs=(IBR_RULES,),
    preparation=PintPreparation(),
)
