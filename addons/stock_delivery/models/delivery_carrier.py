# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.orm.fields_temporal import Datetime
from odoo.tools import float_is_zero
from odoo.tools.float_utils import float_round

from .delivery_request_objects import DeliveryCommodity, DeliveryPackage, DeliveryShipment


class DeliveryCarrier(models.Model):
    _inherit = 'delivery.carrier'

    # -------------------------------- #
    # Internals for shipping providers #
    # -------------------------------- #

    invoice_policy = fields.Selection(
        selection_add=[('real', 'Real cost')],
        ondelete={'real': 'set default'},
        help="Estimated Cost: the customer will be invoiced the estimated cost of the shipping.\n"
        "Real Cost: the customer will be invoiced the real cost of the shipping, the cost of the"
        "shipping will be updated on the SO after the delivery."
    )

    route_ids = fields.Many2many(
        'stock.route', 'stock_route_shipping', 'shipping_id', 'route_id', 'Routes',
        domain=[('shipping_selectable', '=', True)])

    # -------------------------- #
    # API for external providers #
    # -------------------------- #

    def send_shipping(self, pickings):
        """ Group the pickings into shipments and send each shipment to its carrier.

        Each carrier's ``<delivery_type>_send_shipping(shipment)`` receives one
        ``DeliveryShipment`` and returns one dict, of the format below.

        Errors:
        - If the shipment could not be created, raise a ``UserError``: the shipment
          is skipped, and its message is posted on the pickings.
        - If the shipment was created but something went wrong afterward (a return
          label, a warning from the carrier), do not raise, as that would discard a
          shipment that exists at the carrier. Add the message to ``error_messages``.

        :param pickings: A recordset of pickings
        :returns: A dictionary with following structure:
            {
                picks: {
                    'exact_price': price,
                    'tracking_number': string,
                    'delivery_labels': [(name, bytes)],
                    'return_labels': [(name, bytes)],
                    'shipment_docs': [(name, bytes)],
                    'error_messages': [string],
                },
            }
            picks: the pickings of the shipment
        :rtype: dict[stock.picking, dict]
        """
        if not pickings or not pickings.carrier_id:
            return {}
        results = {}
        shipments = self._get_shipments_from_pickings(pickings)
        for shipment in shipments:
            picks = shipment.picking_ids
            carrier = picks.carrier_id
            if hasattr(carrier, '%s_send_shipping' % carrier.delivery_type):
                try:
                    with self.env.cr.savepoint():
                        res = getattr(carrier, '%s_send_shipping' % carrier.delivery_type)(shipment)
                except UserError as e:
                    res = {
                        'error_messages': [str(e)],
                    }
            else:
                res = {
                    'error_messages': [self.env._("%s_send_shipping method not found!", carrier.delivery_type)],
                }
            results[picks] = res
        return results

    def get_return_label(self, shipment, tracking_number=None, origin_date=None):
        """ Ask the carrier for a return label for a shipment.

        A ``UserError`` raised by the carrier's ``<delivery_type>_get_return_label`` is
        caught and returned in ``error_messages``.

        :param shipment: the DeliveryShipment to return
        :return: A dict of the format:
        {
            'tracking_number': string,
            'return_labels': [(name, bytes)],
            'shipment_docs': [(name, bytes)],
            'error_messages': [string],
        }
        """
        self.ensure_one()
        if self.can_generate_return:
            try:
                with self.env.cr.savepoint():
                    result = getattr(self, '%s_get_return_label' % self.delivery_type)(shipment, tracking_number, origin_date)
            except UserError as e:
                result = {'error_messages': [str(e)]}
            return result
        return {'error_messages': [self.env._('This carrier cannot generate return labels.')]}

    def get_return_label_prefix(self):
        return 'LabelReturn-%s' % self.delivery_type

    def _get_delivery_label_prefix(self):
        return 'LabelShipping-%s' % self.delivery_type

    def _get_delivery_doc_prefix(self):
        return 'ShippingDoc-%s' % self.delivery_type

    def get_tracking_link(self, picking):
        """ Ask the tracking link to the service provider

        :param picking: record of stock.picking
        :returns: an URL containing the tracking link or None
        :rtype: str | None
        """
        self.ensure_one()
        if hasattr(self, '%s_get_tracking_link' % self.delivery_type):
            return getattr(self, '%s_get_tracking_link' % self.delivery_type)(picking)
        return None

    def cancel_shipment(self, picking):
        """ Cancel a shipment

        :param picking: to cancel picking
        """
        self.ensure_one()
        picking.ensure_one()
        if hasattr(self, '%s_cancel_shipment' % self.delivery_type):
            res = getattr(self, '%s_cancel_shipment' % self.delivery_type)(picking)
            if picking.carrier_tracking_ref:
                picking._remove_tracking_numbers()
            return res
        return self.env['stock.picking']

    def _get_default_package_type(self):
        return self.env['stock.package.type']

    def _get_default_custom_package_code(self):
        """ Some delivery carriers require a prefix to be sent in order to use custom
        packages (ie not official ones). This optional method will return it as a string.
        """
        self.ensure_one()
        if hasattr(self, '_%s_get_default_custom_package_code' % self.delivery_type):
            return getattr(self, '_%s_get_default_custom_package_code' % self.delivery_type)()
        return False

    # -------------------------------- #
    # get default packages/commodities #
    # -------------------------------- #

    def _get_shipment_from_order(self, order):
        # Gathering packages
        packages = []
        total_cost = 0
        for line in order.order_line.filtered(lambda line: not line.is_delivery and not line.display_type):
            total_cost += self._product_price_to_company_currency(line.product_qty, line.product_id, order.company_id)

        total_weight = order._get_estimated_weight() + self._get_default_package_type().base_weight
        order_weight = self.env.context.get('order_weight', False)
        total_weight = order_weight or total_weight
        if float_is_zero(total_weight, precision_digits=self.env['decimal.precision'].precision_get('Stock Weight')):
            weight_uom_name = self.env['product.template']._get_weight_uom_name_from_ir_config_parameter()
            raise UserError(self.env._("The package cannot be created because the total weight of the products in the order is 0.0 %s", weight_uom_name))
        # If max weight == 0 => division by 0. If this happens, we want to have
        # more in the max weight than in the total weight, so that it only
        # creates ONE package with everything.
        max_weight = self._get_default_package_type().max_weight or total_weight + 1
        total_full_packages = int(total_weight / max_weight)
        last_package_weight = total_weight % max_weight

        package_weights = [max_weight] * total_full_packages + ([last_package_weight] if last_package_weight else [])
        partial_cost = total_cost / len(package_weights)  # separate the cost uniformly
        order_commodities = self._get_commodities_from_order(order)

        # Split the commodities value uniformly as well
        for commodity in order_commodities:
            commodity.monetary_value /= len(package_weights)
            commodity.qty = max(1, commodity.qty // len(package_weights))

        for weight in package_weights:
            packages.append(DeliveryPackage(
                # The parcel
                name='Bulk Content',
                package_type=self._get_default_package_type(),
                weight=weight,
                # Its contents and value
                commodities=order_commodities,
                total_cost=partial_cost,
                # Paperwork
                pickings=self.env['stock.picking'],
                reference=order.name,
            ))

        shipper = order.warehouse_id.partner_id or order.company_id.partner_id
        recipient = order.partner_shipping_id
        return DeliveryShipment(
            # From where to where
            shipper=shipper,
            sold_to=order.partner_invoice_id,
            recipient=recipient,
            is_return=False,
            # Its value
            currency=order.company_id.currency_id,
            commodity_currency=order.currency_id,
            # Shipment data and paperwork
            pickings=self.env['stock.picking'],
            order=order,
            company=order.company_id,
            carrier=self,
            incoterm=order.incoterm or order.company_id.incoterm_id,
            shipping_date=order.expected_date,
            needs_commercial_invoice=shipper.country_id != recipient.country_id,
            # Contents
            packages=packages,
        )

    def _get_shipments_from_pickings(self, pickings):
        if not pickings:
            return []

        shipments = []
        send_packages = self.env['stock.package']
        groups = self._get_groups_from_stock_move_lines(pickings.move_line_ids)
        for (group_company, group_warehouse, group_carrier, group_sold_to, group_partner, _batch_or_picking), group_move_lines in groups.items():
            if len(set(group_move_lines.picking_id.mapped('is_return_picking'))) > 1:
                raise UserError(self.env._("Deliveries and returns cannot be shipped together: %(picking_names)s", picking_names=group_move_lines.picking_id.mapped('name')))
            # Gather all packages
            packages = []
            shipment_pickings = group_move_lines.picking_id
            orders = shipment_pickings.sale_id
            commodity_currency = orders.currency_id or group_company.currency_id
            for package, package_move_lines in group_move_lines.grouped('result_package_id').items():
                if package and package in send_packages:
                    raise UserError(self.env._("Package %(package)s contains items for more than one shipment. A package can only hold items "
                        "going to the same recipient, sold to the same invoice address, with the same carrier, from the same warehouse and batch. Please repack it.", package=package.name,
                    ))
                send_packages |= package
                total_cost = 0.0
                for move_line in package_move_lines:
                    total_cost += self._product_price_to_company_currency(move_line.quantity, move_line.product_id, group_company)
                if package:
                    weight = package.shipping_weight or package.weight
                else:
                    weight = sum(ml.uom_id._compute_quantity(ml.quantity, ml.product_id.uom_id) * ml.product_id.weight for ml in package_move_lines) + group_carrier._get_default_package_type().base_weight
                packages.append(DeliveryPackage(
                    # The parcel
                    name=package.name if package else (', '.join(package_move_lines.picking_id.batch_id.mapped('name')) or 'Bulk Content'),
                    package_type=package.package_type_id if package else group_carrier._get_default_package_type(),
                    weight=weight,
                    # Its contents and value
                    commodities=self._get_commodities_from_stock_move_lines(package_move_lines, commodity_currency),
                    total_cost=total_cost,
                    # Paperwork
                    pickings=package_move_lines.picking_id,
                    reference=', '.join(package_move_lines.picking_id.sale_id.mapped('name') or package_move_lines.picking_id.mapped('name')),
                ))
            # Gathering shipment information
            is_return_shipment = shipment_pickings[:1].is_return_picking
            incoterm = orders.incoterm or group_company.incoterm_id
            if is_return_shipment and len(packages) > 1:
                raise UserError(self.env._("Multiple packages not supported for returns!"))
            if len(commodity_currency) > 1 or len(incoterm) > 1:
                raise UserError(self.env._("A shipment can't hold pickings from sale orders with different currencies or incoterms."))
            if group_carrier.delivery_type != 'in_house' and float_is_zero(sum(p.weight for p in packages), precision_digits=self.env['decimal.precision'].precision_get('Stock Weight')):
                weight_uom_name = self.env['product.template']._get_weight_uom_name_from_ir_config_parameter()
                raise UserError(self.env._("The shipment cannot be created because the total weight of its products is 0.0 %s", weight_uom_name))

            shipments.append(DeliveryShipment(
                # From where to where
                shipper=group_warehouse.partner_id or group_company.partner_id,
                sold_to=group_sold_to or group_partner,
                recipient=group_partner,
                is_return=is_return_shipment,
                # Its value
                currency=group_company.currency_id,
                commodity_currency=commodity_currency,
                # Shipment data and paperwork
                pickings=shipment_pickings,
                company=group_company,
                carrier=group_carrier,
                incoterm=incoterm,
                shipping_date=max(shipment_pickings.mapped('scheduled_date'), default=Datetime.now()),
                needs_commercial_invoice=any(p._should_generate_commercial_invoice() for p in shipment_pickings),
                # Contents
                packages=packages,
            ))
        return shipments

    @api.model
    def _get_commodities_from_order(self, order):
        commodities = []

        for line in order.order_line.filtered(lambda line: not line.is_delivery and not line.display_type and line.product_id.type == 'consu'):
            unit_quantity = line.product_uom_id._compute_quantity(line.product_uom_qty, line.product_id.uom_id)
            rounded_qty = max(1, float_round(unit_quantity, precision_digits=0))
            country_of_origin = line.product_id.country_of_origin.code or order.warehouse_id.partner_id.country_id.code
            line_total = line.price_total or line._get_pricelist_price() * line.product_uom_qty
            commodities.append(DeliveryCommodity(
                product=line.product_id,
                sale_line=line,
                amount=rounded_qty,
                unrounded_quantity=unit_quantity,
                monetary_value=line_total / rounded_qty,
                country_of_origin=country_of_origin,
            ))

        return commodities

    @api.model
    def _get_commodities_from_stock_move_lines(self, move_lines, commodity_currency):
        commodities = []

        product_lines = move_lines.filtered(lambda line: line.product_id.type == 'consu')
        for (product, sale_line), lines in product_lines.grouped(lambda x: (x.product_id, x.move_id.sale_line_id)).items():
            unit_quantity = sum(ml.uom_id._compute_quantity(ml.quantity, product.uom_id) for ml in lines)
            rounded_qty = max(1, float_round(unit_quantity, precision_digits=0))
            country_of_origin = product.country_of_origin.code or lines[0].picking_id.picking_type_id.warehouse_id.partner_id.country_id.code
            total = sum(lines.mapped('sale_price'))
            if sale_line.product_id != product:
                # No sale line, or a kit component: sale_price is the list price in the product's currency
                total = product.currency_id._convert(total, commodity_currency, lines.company_id[:1], fields.Date.today(), round=False)
            commodities.append(DeliveryCommodity(
                product=product,
                sale_line=sale_line,
                amount=rounded_qty,
                unrounded_quantity=unit_quantity,
                monetary_value=total / rounded_qty,
                country_of_origin=country_of_origin,
            ))
        return commodities

    def _product_price_to_company_currency(self, quantity, product, company):
        return company.currency_id._convert(quantity * product.standard_price, product.currency_id, company)

    @staticmethod
    def _get_groups_from_stock_move_lines(move_lines):
        return move_lines.grouped(lambda line: (
            line.company_id,
            line.picking_id.picking_type_id.warehouse_id,
            line.picking_id.carrier_id,
            line.picking_id.sale_id.partner_invoice_id,
            line.picking_id.partner_id,
            line.picking_id.batch_id or line.picking_id,
        ))

    # ------------------------------ #
    # In-house delivery type methods #
    # ------------------------------ #

    def in_house_send_shipping(self, shipment):
        price = 0.0
        for so in shipment.picking_ids.sale_id:
            order_price = self._get_price_available(so)
            price += self.fixed_price if order_price is None else order_price
        price += sum(self.fixed_price for p in shipment.picking_ids if not p.sale_id)
        return {
            'exact_price': price,
        }

    def in_house_get_tracking_link(self, picking):
        if self.tracking_url and picking.carrier_tracking_ref:
            return self.tracking_url.replace("<shipmenttrackingnumber>", picking.carrier_tracking_ref)
        return False

    def in_house_cancel_shipment(self, pickings):
        raise NotImplementedError()
