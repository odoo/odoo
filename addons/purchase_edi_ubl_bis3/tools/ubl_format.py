"""The Peppol BIS Ordering 3 order of a purchase order: the company is the buyer, the vendor the seller."""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import DocKind, Section
from odoo.addons.account_edi_ubl_cii.ubl_format.order import (
    ORDER,
    OrderLines,
    OrderPreparation,
)
from odoo.addons.account_edi_ubl_cii.ubl_format.order_reading import (
    OrderAllowanceCharges,
    OrderLineItems,
    OrderParty,
    OrderText,
)

# OrderTypeCode 105 "Purchase order", a synonym of 220 "Order" in the UNCL1001 subset of T01.
PURCHASE_ORDER_KIND = DocKind('order', 'order', 'ordering', 105)


class PurchaseOrderPreparation(OrderPreparation):

    def _parties(self, order):
        customer = order.company_id.partner_id.commercial_partner_id
        return order.partner_id, customer, order.dest_address_id or self._delivery_partner(customer)


class PurchaseOrderReferences(Section):
    """ The vendor's reference, as the quotation the order confirms. """

    def build(self, ctx):
        partner_ref = ctx.order.partner_ref
        ctx.document_node['cac:QuotationDocumentReference'] = {'cbc:ID': {'_text': partner_ref}} if partner_ref else None


class PurchaseOrderLines(OrderLines):
    """ The items are named and identified by the vendor's pricelist (product.supplierinfo) when it gives
    a code or a name. The buyer's identifier is the internal reference of the product.
    """

    def _supplier_info(self, base_line):
        product = base_line['product_id']
        return product.variant_seller_ids.filtered(
            lambda info: info.partner_id == base_line['partner_id']
            and (info.product_id == product or (not info.product_id and info.product_tmpl_id == product.product_tmpl_id))
            and (info.product_code or info.product_name),
        )[:1]

    def _item_name_description_nodes(self, ctx, base_line):
        nodes = super()._item_name_description_nodes(ctx, base_line)
        if product_name := self._supplier_info(base_line).product_name:
            nodes['cbc:Name'] = {'_text': product_name}
        return nodes

    def _item_identification_nodes(self, ctx, base_line):
        product = base_line['product_id']
        product_code = self._supplier_info(base_line).product_code
        return {
            **super()._item_identification_nodes(ctx, base_line),
            'cac:BuyersItemIdentification': {'cbc:ID': {'_text': product.default_code or product.id}},
            'cac:SellersItemIdentification': {'cbc:ID': {'_text': product_code}} if product_code else None,
        }


# -------------------------------------------------------------------------
# IMPORT
# -------------------------------------------------------------------------

class PurchaseOrderLineItems(OrderLineItems):

    def _adapt(self, ictx, line_tree, line_vals):
        super()._adapt(ictx, line_tree, line_vals)
        line_vals['product_qty'] = line_vals.pop('quantity')
        if line_vals.get('product_uom_id'):
            line_vals['uom_id'] = line_vals.pop('product_uom_id')


PURCHASE_ORDER_READERS = {
    'partner': OrderParty('SellerSupplier', 'partner_id'),
    'reference': OrderText('./{*}ID', 'partner_ref'),
    'origin': OrderText('./{*}OriginatorDocumentReference/{*}ID', 'origin'),
    'delivery': OrderParty('Delivery', 'dest_address_id'),
    'lines': PurchaseOrderLineItems('purchase'),
    'allowance_charges': OrderAllowanceCharges('purchase'),
}


# -------------------------------------------------------------------------
# FORMAT
# -------------------------------------------------------------------------

PURCHASE_ORDER = ORDER.derive(
    code='purchase_order',
    sections={'references': PurchaseOrderReferences(), 'lines': PurchaseOrderLines()},
    kinds={PURCHASE_ORDER_KIND.code: PURCHASE_ORDER_KIND},
    preparation=PurchaseOrderPreparation(),
    readers=PURCHASE_ORDER_READERS,
)
