"""The Peppol BIS Ordering 3 order of a sale order, as the customer would send it: the customer is
the buyer, the company the seller.
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Section
from odoo.addons.account_edi_ubl_cii.ubl_format.order import ORDER, OrderPreparation
from odoo.addons.account_edi_ubl_cii.ubl_format.order_reading import (
    OrderAllowanceCharges,
    OrderLineItems,
    OrderParty,
    OrderText,
)


class SaleOrderPreparation(OrderPreparation):

    def _parties(self, order):
        customer = order.partner_id
        return (
            order.company_id.partner_id.commercial_partner_id,
            customer,
            order.partner_shipping_id or self._delivery_partner(customer),
        )


class SaleOrderReferences(Section):
    """ The validity end date of the quotation, and the customer's reference as originator document. """

    def build(self, ctx):
        order = ctx.order
        ctx.document_node.update({
            'cac:ValidityPeriod': {'cbc:EndDate': {'_text': order.validity_date}} if order.validity_date else None,
            'cac:OriginatorDocumentReference': {'cbc:ID': {'_text': order.client_order_ref}} if order.client_order_ref else None,
        })


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class SaleOrderCustomer(OrderParty):
    """ The customer (BuyerCustomerParty), set on the order at once: the products of the lines are also
    found through the references it gave to them (customer.product.reference).
    """

    def read(self, ictx):
        partner = super().read(ictx)
        if partner:
            ictx.order.partner_id = partner.id
        return partner


class SaleOrderLineItems(OrderLineItems):
    """ The lines of the sale order. A product is also found by its variant identifiers (ExtendedID) and by
    the customer's reference (BuyersItemIdentification); without product, the line keeps that reference.
    The prices and discounts are the ones of the sale order, not the ones of the customer.
    """

    def _product_values(self, ictx, line_tree):
        find_value = ictx.builder._find_value
        return {
            **super()._product_values(ictx, line_tree),
            'variant_barcode': find_value('./cac:Item/cac:StandardItemIdentification/cbc:ExtendedID', line_tree),
            'variant_default_code': find_value('./cac:Item/cac:SellersItemIdentification/cbc:ExtendedID', line_tree),
            'edi_customer_product_ref': find_value('./cac:Item/cac:BuyersItemIdentification/cbc:ID', line_tree),
        }

    def _product(self, ictx, product_values):
        if product := super()._product(ictx, product_values):
            return product
        return ictx.env['customer.product.reference'].sudo().find_product_matching_reference(
            ictx.order.partner_id, product_values['edi_customer_product_ref'],
        )

    def _adapt(self, ictx, line_tree, line_vals):
        super()._adapt(ictx, line_tree, line_vals)
        line_vals['product_uom_qty'] = line_vals.pop('quantity')
        if not line_vals.get('product_id'):
            line_vals['edi_customer_product_ref'] = ictx.builder._find_value('./cac:Item/cac:BuyersItemIdentification/cbc:ID', line_tree)
        if line_vals.get('discount'):
            line_vals.pop('discount')

    def post_process(self, ictx):
        lines_with_products = ictx.order.order_line.filtered('product_id')
        lines_with_products._compute_price_unit()
        lines_with_products._compute_discount()


SALE_ORDER_READERS = {
    'note': None,  # The terms and conditions of the sale order take precedence over the note of the customer.
    'partner': SaleOrderCustomer('BuyerCustomer', 'partner_id'),
    'reference': OrderText('./{*}ID', 'client_order_ref'),
    'origin': OrderText('./{*}QuotationDocumentReference/{*}ID', 'origin'),
    'delivery': OrderParty('Delivery', 'partner_shipping_id'),
    'lines': SaleOrderLineItems('sale'),
    'allowance_charges': OrderAllowanceCharges('sale'),
}


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

SALE_ORDER = ORDER.derive(
    code='sale_order',
    sections={'references': SaleOrderReferences()},
    preparation=SaleOrderPreparation(),
    readers=SALE_ORDER_READERS,
)
