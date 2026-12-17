# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    delivery_type = fields.Selection(related="carrier_id.delivery_type")

    def _compute_warehouse_id(self):
        """Override of `website_sale_stock` to avoid recomputations for in_store orders
        when the warehouse was set by the pickup_location_data."""
        in_store_orders_with_pickup_data = self.filtered(
            lambda so: (
                so.carrier_id.delivery_type == "in_store"
                and so.partner_shipping_id.pickup_location_data
            )
        )
        super(SaleOrder, self - in_store_orders_with_pickup_data)._compute_warehouse_id()
        for order in in_store_orders_with_pickup_data:
            order.warehouse_id = order.partner_shipping_id.pickup_location_data["id"]

    def _compute_fiscal_position_id(self):
        """Override of `sale` to set the fiscal position matching the selected pickup location
        for pickup in-store orders."""
        in_store_orders = self.filtered(
            lambda so: (
                so.carrier_id.delivery_type == "in_store"
                and so.partner_shipping_id.pickup_location_data
            )
        )
        AccountFiscalPosition = self.env["account.fiscal.position"].sudo()
        for order in in_store_orders:
            order.fiscal_position_id = AccountFiscalPosition.with_company(
                order.company_id
            )._get_fiscal_position(order.partner_id, delivery=order.warehouse_id.partner_id)
        super(SaleOrder, self - in_store_orders)._compute_fiscal_position_id()

    def _set_delivery_method(self, delivery_method, rate=None):
        """Override of `website_sale` to recompute warehouse and fiscal position when a new
        delivery method is not in-store anymore."""
        self.ensure_one()
        was_in_store_order = (
            self.carrier_id.delivery_type == "in_store"
            and delivery_method.delivery_type != "in_store"
        )
        super()._set_delivery_method(delivery_method, rate=rate)
        if was_in_store_order:
            fpos_before = self.fiscal_position_id
            self._compute_warehouse_id()
            self._compute_fiscal_position_id()
            if fpos_before != self.fiscal_position_id:
                self._recompute_taxes()

    def _verify_cart_after_update(self):
        """Override of `website_sale` to recompute the warehouse when the in-store delivery method
        is removed because the cart has services used on site, as its goods are then collected
        where the services are used, see `_has_deliverable_products`."""
        was_in_store_order = self.carrier_id.delivery_type == "in_store"
        super()._verify_cart_after_update()
        if was_in_store_order and not self.carrier_id:
            self._compute_warehouse_id()

    def _get_preferred_delivery_method(self, available_delivery_methods):
        """Override to exclude delivery methods that cannot fulfill the order."""
        return super()._get_preferred_delivery_method(
            available_delivery_methods.filtered(self._can_be_delivered_with)
        )

    def set_pickup_location(self, pickup_location_data):
        """Override `website_sale` to set the pickup location for in-store delivery methods.
        Set account fiscal position depending on selected pickup location to correctly calculate
        taxes.
        """
        super().set_pickup_location(pickup_location_data)
        if self.carrier_id.delivery_type != "in_store":
            return

        fpos_before = self.fiscal_position_id
        warehouse_before = self.warehouse_id
        if self.partner_shipping_id.pickup_location_data:
            self.warehouse_id = self.partner_shipping_id.pickup_location_data["id"]
            self._compute_fiscal_position_id()
        else:
            self._compute_warehouse_id()
        if fpos_before != self.fiscal_position_id:
            self._recompute_taxes()
        if warehouse_before != self.warehouse_id:
            self._set_estimated_commitment_date()

    def _is_cart_ready_for_checkout(self):
        """Override of `website_sale` to check that the goods of carts with services used on site
        are in stock in the website's warehouse, which ships them, as `_is_cart_ready_for_delivery`
        does for deliveries, which these carts skip."""
        ready = super()._is_cart_ready_for_checkout()
        if (
            ready
            and self.onsite_address_id
            and (wh_id := self._get_shop_warehouse_id())
            and not self._is_in_stock(wh_id, add_alerts=True)
        ):
            self._add_warning_alert(
                self.env._("Unfortunately, there is no longer enough stock to fulfill your order.")
            )
            return False
        return ready

    def _is_cart_ready_for_delivery(self):
        """Override of `website_sale` to include errors if no pickup location is selected and to
        ensure the cart is available in the selected store, even if out-of-stock orders are
        allowed."""
        ready = super()._is_cart_ready_for_delivery()

        in_store = self.carrier_id.delivery_type == "in_store"
        if in_store and not self.partner_shipping_id.pickup_location_data:
            self._add_blocking_alert(self.env._("Please choose a store to collect your order."))
            return False

        # `_is_cart_ready_for_checkout` to checks stock in all available warehouses on the website
        # (store warehouses included); this checks for the selected warehouse/store only.
        wh_id = self.warehouse_id.id if in_store else self._get_shop_warehouse_id()
        if wh_id and not self._is_in_stock(wh_id, add_alerts=True):
            self._add_blocking_alert(
                self.env._("Some products are not available in the selected store.")
                if in_store
                else self.env._(
                    "Unfortunately, we can not deliver this order with the selected delivery"
                    " method. Please update your choice and try again."
                )
            )
            return False

        return ready

    # === TOOLING ===#

    def _prepare_in_store_default_location_data(self):
        """Prepare the default pickup location values for each in-store delivery method available
        for the order."""
        default_pickup_locations = {}
        for dm in self._get_delivery_methods():
            if dm.delivery_type == "in_store" and len(dm.warehouse_ids) == 1:
                pickup_location_data = dm.warehouse_ids[0]._prepare_pickup_location_data()
                if pickup_location_data:
                    default_pickup_locations[dm.id] = {
                        "pickup_location_data": pickup_location_data,
                        "insufficient_stock_data": self._get_insufficient_stock_data(
                            pickup_location_data["id"]
                        ),
                    }

        return {"default_pickup_locations": default_pickup_locations}

    def _is_in_stock(self, wh_id, *, add_alerts=False):
        """Check whether all storable products of the cart are in stock in the given warehouse.

        :param int wh_id: The warehouse in which to check the stock, as a `stock.warehouse` id.
        :param bool add_alerts: Wheter to add stock alerts on the unavailable order lines.
        :return: Whether all storable products are in stock.
        :rtype: bool
        """
        return not self._get_insufficient_stock_data(wh_id, add_alerts=add_alerts)

    def _get_insufficient_stock_data(self, wh_id, *, add_alerts=False, **kwargs):
        """Return the mapping of order lines with insufficient stock in the given warehouse to their
        maximum available quantity in the line's UoM.
        If there are multiple order lines for the same product, consider the sum of their
        quantities.

        :param int wh_id: The warehouse in which to check the stock, as a `stock.warehouse` id.
        :param bool add_alerts: Wheter to add stock alerts on the unavailable order lines.
        :return: The mapping of order lines to their maximum available quantity.
        :rtype: dict
        """
        insufficient_stock_data = {}
        for product, ols in self.order_line.grouped("product_id").items():
            if not product.is_storable or product.allow_out_of_stock_order:
                continue
            free_qty = product._get_free_qty(warehouse_id=wh_id, **kwargs)
            for ol in ols:
                free_qty_in_uom = product.uom_id._compute_quantity(
                    free_qty, ol.product_uom_id, rounding_method="DOWN"
                )
                # Round down as only integer quantities can be sold.
                free_qty_in_uom = max(int(free_qty_in_uom), 0)
                line_qty_in_uom = ol.product_uom_qty
                if line_qty_in_uom > free_qty_in_uom:  # Not enough stock.
                    # Set a warning on the order line.
                    insufficient_stock_data[ol] = free_qty_in_uom
                    if add_alerts:
                        ol._add_warning_alert(
                            ol._get_shop_warning_stock(line_qty_in_uom, free_qty_in_uom)
                        )
                free_qty -= ol.product_uom_id._compute_quantity(line_qty_in_uom, product.uom_id)
        return insufficient_stock_data

    def _set_in_store_delivery_line(self, in_store_dm):
        """Set the given in-store delivery method on the order if its rate can be computed.

        :param delivery.carrier in_store_dm: The in-store delivery method to set.
        :return: Whether the delivery line was set.
        :rtype: bool
        """
        self.ensure_one()
        rate = in_store_dm.rate_shipment(self)
        if rate["success"]:
            self.set_delivery_line(in_store_dm, rate["price"])
        return rate["success"]

    def _apply_pending_cac_selection(self, selection):
        """Apply the pickup/delivery selection."""
        self.ensure_one()
        if selection.get("type") == "in_store":
            in_store_dm = self.website_id.sudo().in_store_dm_id
            if not in_store_dm or not self._set_in_store_delivery_line(in_store_dm):
                return
            self.set_pickup_location(selection["pickup_location_data"])
        elif selection.get("type") == "delivery":
            delivery_method = (
                self.env["delivery.carrier"].sudo().browse(selection.get("dm_id")).exists()
            )
            if delivery_method and delivery_method.id in self._get_delivery_methods().ids:
                self._set_delivery_method(delivery_method)

    def _can_be_delivered_with(self, delivery_method):
        """Determine whether the order can be delivered using the given delivery method.

        :rtype: bool
        """
        self.ensure_one()

        if delivery_method.delivery_type == "in_store":
            wh_ids = delivery_method.warehouse_ids.ids
        else:
            wh_ids = [self._get_shop_warehouse_id()]

        return any(map(self._is_in_stock, wh_ids))
