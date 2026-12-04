"""Peppol BIS Ordering 3: the Order transaction (T01), sent by the buyer to the seller.

https://docs.peppol.eu/poacc/upgrade-3/profiles/28-ordering/
https://docs.peppol.eu/poacc/upgrade-3/syntax/Order/tree/
https://docs.peppol.eu/poacc/upgrade-3/rules/T01/

ORDER is the document of an order, whatever its Odoo model: the purchase and sale order formats derive
from it with the parties of their order (`OrderPreparation._parties`) and their references. Its readers
import an order document (see order_reading.py): the formats of the sale and purchase orders add the
readers of their partners, references and lines.

An order is no EN 16931 invoice. Compared to the invoice sections, the order ones have:
* a buyer (BuyerCustomerParty) and a seller (SellerSupplierParty), the seller without tax scheme;
* no capped address nor item name ([BR-FR-MAP-17/BR-FR-MAP-19] are invoice rules);
* a delivery without actual delivery date;
* a single TaxTotal, the tax amount in the order currency, without breakdown (TaxSubtotal);
* an AnticipatedMonetaryTotal instead of the LegalMonetaryTotal;
* order lines (OrderLine/LineItem) whose discount only gives its amount.
"""
from odoo.tools import html2plaintext

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import FloatFmt
from odoo.addons.account_edi_ubl_cii.tools import Order
from odoo.addons.account_edi_ubl_cii.ubl_format.core import DocKind, Section, UblFormat
from odoo.addons.account_edi_ubl_cii.ubl_format.order_reading import (
    ORDER_READERS,
    OrderImport,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.sections import (
    CustomerParty,
    CustomizationId,
    Delivery,
    DocumentAllowanceCharges,
    En16931Preparation,
    LegalMonetaryTotal,
    LinesWithoutDiscountReason,
    ProfileId,
    SupplierParty,
    TaxCategories,
    TaxTotal,
    partner_address_node,
    withholding_amount,
)

# OrderTypeCode (UNCL1001 subset of T01): 220 "Order" by default.
ORDER_KIND = DocKind('order', 'order', 'ordering', 220)


# -------------------------------------------------------------------------
# EXPORT VALUES
# -------------------------------------------------------------------------

class OrderPreparation(En16931Preparation):
    """ The export values of an order: its parties, its currency and the base lines of its order lines,
    adapted as the invoice ones (positive prices, emptying taxes as lines, amounts rounded as exported).
    """

    def prepare(self, builder, order):
        AccountTax = builder.env['account.tax']
        company = order.company_id
        supplier, customer, delivery = self._parties(order)
        vals = {
            'order': order,
            'company': company,
            'currency': order.currency_id,
            'supplier': supplier,
            'customer': customer,
            'delivery': delivery,
        }
        builder._define_document_type(vals, 'order')

        base_lines = [line._prepare_base_line_for_taxes_computation() for line in order.order_line if not line.display_type]
        AccountTax._add_tax_details_in_base_lines(base_lines, company)
        AccountTax._round_base_lines_tax_details(base_lines, company)
        vals['base_lines'] = base_lines
        self._adapt_base_lines(builder, vals)
        return vals

    def _parties(self, order):
        """ The seller, the buyer and the deliver-to partner of `order`. """
        raise NotImplementedError

    @staticmethod
    def _delivery_partner(customer):
        """ The first delivery address of `customer`, else the customer itself. """
        return customer.child_ids.filtered(lambda child: child.type == 'delivery')[:1] or customer


# -------------------------------------------------------------------------
# HEADER
# -------------------------------------------------------------------------

class OrderHeader(Section):
    """ Order identifier, issue date, type code, note (0..1) and currency. """

    def build(self, ctx):
        order = ctx.order
        note = order.note and html2plaintext(order.note)
        ctx.document_node.update({
            'cbc:ID': {'_text': order.name},
            'cbc:IssueDate': {'_text': order.create_date.date()},
            'cbc:OrderTypeCode': {'_text': ctx.kind.type_code},
            'cbc:Note': {'_text': note} if note else None,
            'cbc:DocumentCurrencyCode': {'_text': ctx.currency.name},
        })


# -------------------------------------------------------------------------
# PARTIES
# -------------------------------------------------------------------------

class OrderPartyMixin:

    def _address_node(self, ctx, partner):
        return partner_address_node(partner, capped=False)


class SellerSupplierParty(OrderPartyMixin, SupplierParty):
    """ The seller. [PEPPOL-T01] It has no PartyTaxScheme. """
    NODES = {'supplier': 'cac:SellerSupplierParty'}

    def _tax_scheme_nodes(self, ctx, partner):
        return []

    def _national_tax_scheme_nodes(self, ctx, partner):
        return []


class BuyerCustomerParty(OrderPartyMixin, CustomerParty):
    """ The buyer. """
    NODES = {'customer': 'cac:BuyerCustomerParty'}


class OrderDelivery(Delivery):
    """ Delivery (0..1): the deliver-to location (its GLN and address) and party name.

    [PEPPOL-T01] No actual delivery date: the order requests the delivery.
    """

    def _address_node(self, ctx, partner):
        return partner_address_node(partner, capped=False)

    def _actual_delivery_date(self, ctx):
        return None


# -------------------------------------------------------------------------
# PAYMENT TERMS
# -------------------------------------------------------------------------

class OrderPaymentTerms(Section):
    """ Payment terms (0..1): the name of the order's payment term. """

    def build(self, ctx):
        payment_term = ctx.order.payment_term_id
        ctx.document_node['cac:PaymentTerms'] = {'cbc:Note': {'_text': payment_term.name}} if payment_term else None


# -------------------------------------------------------------------------
# LINES
# -------------------------------------------------------------------------

class OrderLines(LinesWithoutDiscountReason):
    """ Order lines (1..n): cac:OrderLine/cac:LineItem. The global discounts are document allowances. """
    item_name_max_length = None

    def build(self, ctx, filter_function=None):
        ctx.document_node['cac:OrderLine'] = [
            ctx.add_line({'cac:LineItem': self._line_node(ctx, base_line, index)}, base_line, index)
            for index, base_line in enumerate(self._base_lines(ctx, filter_function), start=1)
        ]

    def _line_node(self, ctx, base_line, index):
        allowance_charge_nodes = self._allowance_charge_nodes(ctx, base_line)
        return {
            'cbc:ID': {'_text': index},
            'cbc:Quantity': {
                '_text': base_line['quantity'],
                'unitCode': base_line['product_uom_id']._get_unece_code(),
            },
            'cbc:LineExtensionAmount': self._line_extension_amount_node(ctx, base_line, allowance_charge_nodes),
            'cac:AllowanceCharge': allowance_charge_nodes,
            'cac:Price': self._price_node(ctx, base_line),
            'cac:Item': self._item_node(ctx, base_line),
        }


# -------------------------------------------------------------------------
# TOTALS
# -------------------------------------------------------------------------

class OrderTaxTotal(TaxTotal):
    """ Tax total (0..1): the tax amount in the order currency. [PEPPOL-T01] No TaxSubtotal. """

    def __init__(self):
        super().__init__(tax_currency_total=False)

    def _default_exemption_reason(self, ctx):
        return None

    def build(self, ctx):
        currency = ctx.currency
        amount = sum(
            tax_total['amount']
            for tax_total in self.compute(ctx)['cac:TaxTotal'].values()
            if tax_total['currency'] == currency
        )
        ctx.document_node['cac:TaxTotal'] = {
            'cbc:TaxAmount': {
                '_text': FloatFmt(amount, min_dp=currency.decimal_places),
                'currencyID': currency.name,
            },
        }


class AnticipatedMonetaryTotal(LegalMonetaryTotal):
    """ Expected totals of the order (0..1), summed from the rendered lines, allowances/charges and tax
    total ([PEPPOL-T01-R008] to [PEPPOL-T01-R017]). As in an invoice, the withheld taxes are prepaid.
    """

    def build(self, ctx):
        document_node = ctx.document_node
        currency = ctx.currency

        def amount_node(amount):
            return {'_text': FloatFmt(amount, min_dp=currency.decimal_places), 'currencyID': currency.name}

        line_extension_amount = sum(
            line_node['cac:LineItem']['cbc:LineExtensionAmount']['_text']
            for line_node in document_node['cac:OrderLine']
        )
        total_allowance = total_charge = 0.0
        for allowance_charge_node in document_node['cac:AllowanceCharge']:
            if allowance_charge_node['cbc:ChargeIndicator']['_text'] == 'true':
                total_charge += allowance_charge_node['cbc:Amount']['_text']
            else:
                total_allowance += allowance_charge_node['cbc:Amount']['_text']
        tax_exclusive_amount = line_extension_amount - total_allowance + total_charge
        tax_inclusive_amount = tax_exclusive_amount + document_node['cac:TaxTotal']['cbc:TaxAmount']['_text']

        prepaid_amount = withholding_amount(ctx)
        payable_rounding_amount = self._payable_rounding_amount(ctx, tax_inclusive_amount)
        document_node['cac:AnticipatedMonetaryTotal'] = {
            'cbc:LineExtensionAmount': amount_node(line_extension_amount),
            'cbc:TaxExclusiveAmount': amount_node(tax_exclusive_amount),
            'cbc:TaxInclusiveAmount': amount_node(tax_inclusive_amount),
            'cbc:AllowanceTotalAmount': amount_node(total_allowance) if total_allowance else None,
            'cbc:ChargeTotalAmount': amount_node(total_charge) if total_charge else None,
            'cbc:PrepaidAmount': amount_node(prepaid_amount),
            'cbc:PayableRoundingAmount': None if currency.is_zero(payable_rounding_amount) else amount_node(payable_rounding_amount),
            'cbc:PayableAmount': amount_node(tax_inclusive_amount - prepaid_amount + payable_rounding_amount),
        }


# -------------------------------------------------------------------------
# BASE FORMAT
# -------------------------------------------------------------------------

# The sections are built in this order: the tax total and the monetary total read the nodes built before.
ORDER = UblFormat(
    code='peppol_order',
    customization_ids={'ordering': 'urn:fdc:peppol.eu:poacc:trns:order:3'},
    profile_ids={'ordering': 'urn:fdc:peppol.eu:poacc:bis:ordering:3'},
    sections={
        'customization_id': CustomizationId(),
        'profile_id': ProfileId(),
        'header': OrderHeader(),
        'buyer_customer_party': BuyerCustomerParty(),
        'seller_supplier_party': SellerSupplierParty(),
        'delivery': OrderDelivery(),
        'payment_terms': OrderPaymentTerms(),
        'allowance_charges': DocumentAllowanceCharges(),
        'lines': OrderLines(),
        'tax_category': TaxCategories(),
        'tax_total': OrderTaxTotal(),
        'monetary_total': AnticipatedMonetaryTotal(),
    },
    kinds={ORDER_KIND.code: ORDER_KIND},
    preparation=OrderPreparation(),
    templates={'order': Order},
    readers=ORDER_READERS,
    document_import=OrderImport(),
)
