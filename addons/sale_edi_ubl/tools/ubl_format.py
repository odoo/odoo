"""The Peppol BIS Ordering 3 order of a sale order, as the customer would send it: the customer is
the buyer, the company the seller.
"""
from odoo.addons.account_edi_ubl_cii.ubl_format.core import Section
from odoo.addons.account_edi_ubl_cii.ubl_format.order import ORDER, OrderPreparation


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


SALE_ORDER = ORDER.derive(
    code='sale_order',
    sections={'references': SaleOrderReferences()},
    preparation=SaleOrderPreparation(),
)
