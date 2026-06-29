# Part of Odoo. See LICENSE file for full copyright and licensing details.

class DeliveryShipment:
    """ One shipment for a shipping provider: what is shared by all its packages (who sends to
    whom, customs and paperwork), and the packages themselves.

    Shipments are built by ``delivery.carrier._get_shipments_from_pickings`` (to ship) and
    ``delivery.carrier._get_shipment_from_order`` (to rate).
    """
    def __init__(self, *, shipper, sold_to, recipient, is_return=False, currency, commodity_currency,
                 pickings=False, order=False, company=False, carrier=False, incoterm=False,
                 shipping_date=None, needs_commercial_invoice=False, packages):
        # From where to where
        self.shipper_id = shipper
        self.sold_to_id = sold_to
        self.recipient_id = recipient
        self.is_return = is_return
        # Its value
        self.currency_id = currency  # currency of the packages' total_cost: the company currency
        self.commodity_currency_id = commodity_currency  # currency of the commodities' values
        # Shipment data and paperwork
        self.picking_ids = pickings  # all pickings of the shipment
        self.order_id = order
        self.company_id = company or (order and order.company_id) or (pickings and pickings.company_id)
        self.carrier_id = carrier
        self.incoterm_id = incoterm
        self.shipping_date = shipping_date
        self.needs_commercial_invoice = needs_commercial_invoice
        # Contents
        self.packages = packages or []  # list of DeliveryPackage

    @property
    def total_value(self):
        return sum(c.total_value for package in self.packages for c in package.commodities)

    @property
    def freight_cost(self):
        """Delivery price paid by the customer, in the commodity currency. Declared once per
        order: only on the shipment that holds the order's first delivery."""
        cost = 0.0
        for order in self.picking_ids.sale_id:
            deliveries = order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel')
            if deliveries.sorted('id')[:1] in self.picking_ids:
                cost += sum(order.order_line.filtered('is_delivery').mapped('price_total'))
        return cost

    @property
    def reference(self):
        return ", ".join(self.picking_ids.sale_id.mapped('name') or self.picking_ids.mapped('name'))


class DeliveryPackage:
    """ A physical parcel of a shipment (``DeliveryShipment``), with what differs from one parcel
    to the next: its size, weight, content and value. What is shared by all parcels sent together
    (shipper, recipient, currencies, customs) lives on the shipment.

    Weights and dimensions are expressed in the UoMs of the config parameters. ``total_cost`` is
    expressed in the shipment's ``currency_id``.
    """
    def __init__(self, *, name=None, package_type, weight, commodities, total_cost=0, pickings=False,
                 reference=None):
        # The parcel
        self.name = name
        self.dimension = {
            'length': package_type.packaging_length,
            'width': package_type.width,
            'height': package_type.height,
        }
        self.packaging_type = package_type.shipper_package_code or False
        self.weight = weight
        # Its contents and value
        self.commodities = commodities or []  # list of DeliveryCommodity
        self.total_cost = total_cost
        # Paperwork
        self.picking_ids = pickings  # pickings with content in this parcel
        self.reference = reference


class DeliveryCommodity:
    """ A product line of a package, as needed for the customs documents of each provider.
    Quantities are expressed in the product's UoM. Values are expressed in the commodity currency
    (``commodity_currency_id``) of the shipment the commodity belongs to.
    """
    def __init__(self, *, product, sale_line=None, amount, unrounded_quantity=0.0, monetary_value,
                 country_of_origin):
        # The product
        self.product_id = product
        self.sale_line_id = sale_line
        # Its quantity
        self.qty = amount
        self.real_qty = unrounded_quantity or amount
        # Its value and origin, for customs
        self.monetary_value = monetary_value  # unit value, in the shipment's commodity currency
        self.country_of_origin = country_of_origin

    @property
    def total_value(self):
        return self.monetary_value * self.qty
