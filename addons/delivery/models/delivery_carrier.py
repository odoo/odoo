# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import math
import re

import psycopg2

from odoo import SUPERUSER_ID, Command, api, fields, models
from odoo.exceptions import UserError
from odoo.modules.registry import Registry
from odoo.tools.safe_eval import expr_eval

from odoo.addons.base_geolocalize.models.base_geocoder import GeoCodingError

_EARTH_RADIUS_KM = 6371
_KM_PER_MILE = 1.60934


def _haversine_distance(lat1, lon1, lat2, lon2):
    """Compute the straight-line distance in km between two points given in degrees.

    See https://en.wikipedia.org/wiki/Haversine_formula.
    """
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    arcsin = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.atan2(math.sqrt(arcsin), math.sqrt(1 - arcsin))


class DeliveryCarrier(models.Model):
    _name = "delivery.carrier"
    _description = "Delivery Method"
    _order = "sequence, id"

    """A Shipping Provider

    In order to add your own external provider, follow these steps:

    1. Create your model MyProvider that _inherit 'delivery.carrier'
    2. Extend the selection of the field "delivery_type" with a pair
       ('<my_provider>', 'My Provider')
    3. Add your methods:
       <my_provider>_rate_shipment
       <my_provider>_send_shipping
       <my_provider>_get_tracking_link
       <my_provider>_cancel_shipment
       _<my_provider>_get_default_custom_package_code
       (they are documented hereunder)
    """

    name = fields.Char(string="Delivery Method", translate=True, required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(help="Determine the display order", default=100)
    # This field will be overwritten by internal shipping providers by adding their own type.
    delivery_type = fields.Selection(
        string="Provider",
        selection=[("in_house", "In-house Delivery")],
        default="in_house",
        required=True,
    )
    provider_icon = fields.Char(string="Provider Icon", compute="_compute_provider_icon")
    supports_cash_on_delivery = fields.Boolean(compute="_compute_supports_cash_on_delivery")
    allow_cash_on_delivery = fields.Boolean(
        string="Cash on Delivery",
        help="Allow customers to choose Cash on Delivery as their payment method.",
    )
    integration_level = fields.Selection(
        help="Action while validating Delivery Orders.",
        selection=[("rate", "Get Rate"), ("rate_and_ship", "Get Rate and Create Shipment")],
        default="rate_and_ship",
    )
    prod_environment = fields.Boolean(
        string="Environment",
        help="Set to True if your credentials are certified for production.",
        compute="_compute_prod_environment",
        store=True,
    )
    support_test_environment = fields.Boolean(
        string="Test Environment", compute="_compute_support_test_environment"
    )
    debug_logging = fields.Boolean(
        string="Debug logging", help="Log requests in order to ease debugging"
    )
    company_id = fields.Many2one(
        comodel_name="res.company", related="product_id.company_id", store=True, readonly=False
    )
    product_id = fields.Many2one(
        string="Delivery Product",
        comodel_name="product.product",
        ondelete="restrict",
        required=True,
    )
    tracking_url = fields.Char(
        string="Tracking Link",
        help="This option adds a link for the customer in the portal to track their package easily."
        " Use <shipmenttrackingnumber> as a placeholder in your URL.",
    )
    currency_id = fields.Many2one(related="product_id.currency_id")

    invoice_policy = fields.Selection(
        string="Invoicing Policy",
        help="Estimated Cost: the customer will be invoiced the estimated cost of the shipping.",
        selection=[("estimated", "Estimated cost")],
        default="estimated",
        required=True,
    )

    country_ids = fields.Many2many(
        string="Countries",
        comodel_name="res.country",
        relation="delivery_carrier_country_rel",
        column1="carrier_id",
        column2="country_id",
    )
    state_ids = fields.Many2many(
        string="States",
        comodel_name="res.country.state",
        relation="delivery_carrier_state_rel",
        column1="carrier_id",
        column2="state_id",
    )
    zip_prefix_ids = fields.Many2many(
        string="Zip Prefixes",
        help="Prefixes of zip codes that this delivery method applies to. Note that regular"
        " expressions can be used to support countries with varying zip code lengths, i.e. '$'"
        " can be added to end of prefix to match the exact zip (e.g. '100$' will only match"
        " '100' and not '1000')",
        comodel_name="delivery.zip.prefix",
        relation="delivery_zip_prefix_rel",
        column1="carrier_id",
        column2="zip_prefix_id",
    )
    max_distance = fields.Float(
        string="Max Radius",
        help="Straight-line distance from the warehouse beyond which this delivery method is not"
        " offered. Set to 0 for no limit.",
    )
    distance_unit = fields.Selection(
        string="Distance Unit",
        selection=[("km", "km"), ("mi", "mi")],
        compute="_compute_distance_unit",
    )
    pricelist_ids = fields.Many2many(
        string="Pricelists",
        help="The method is available only if the order uses one of these pricelists.",
        comodel_name="product.pricelist",
        relation="delivery_carrier_pricelist_rel",
        column1="carrier_id",
        column2="pricelist_id",
    )

    max_weight = fields.Float()
    weight_uom_name = fields.Char(
        string="Weight unit of measure label", compute="_compute_weight_uom_name"
    )
    max_volume = fields.Float()
    volume_uom_name = fields.Char(
        string="Volume unit of measure label", compute="_compute_volume_uom_name"
    )
    must_have_tag_ids = fields.Many2many(
        string="Must Have Tags",
        help="The method is available only if at least one product of the order has one of these"
        " tags.",
        comodel_name="product.tag",
        relation="product_tag_delivery_carrier_must_have_rel",
    )
    excluded_tag_ids = fields.Many2many(
        string="Excluded Tags",
        help="The method is NOT available if at least one product of the order has one of these"
        " tags.",
        comodel_name="product.tag",
        relation="product_tag_delivery_carrier_excluded_rel",
    )

    carrier_description = fields.Text(
        string="Description",
        help="A description of the delivery method that you want to communicate to your customers"
        " on the Sales Order and sales confirmation email. E.g. instructions for customers to"
        " follow.",
        translate=True,
    )

    margin = fields.Float(help="This percentage will be added to the shipping price.")
    fixed_margin = fields.Float(help="This fixed amount will be added to the shipping price.")
    free_over = fields.Boolean(
        string="Free above",
        help="If the order total amount (shipping excluded) is above or equal to this value, the"
        " customer benefits from a free shipping.",
    )
    amount = fields.Float(
        help="Amount of the order to benefit from a free shipping, expressed in the company"
        " currency.",
        default=1000,
    )

    can_generate_return = fields.Boolean(compute="_compute_can_generate_return")
    return_label_on_delivery = fields.Boolean(
        string="Generate Return Label",
        help="The return label is automatically generated at the delivery.",
    )
    get_return_label_from_portal = fields.Boolean(
        string="Return Label Accessible from Customer Portal",
        help="The return label can be downloaded by the customer from the customer portal.",
    )

    supports_shipping_insurance = fields.Boolean(compute="_compute_supports_shipping_insurance")
    shipping_insurance = fields.Integer(
        string="Insurance Percentage",
        help="Shipping insurance is a service which may reimburse senders whose parcels are lost,"
        " stolen, and/or damaged in transit.",
        default=0,
    )

    price_rule_ids = fields.One2many(
        string="Pricing Rules",
        comodel_name="delivery.price.rule",
        inverse_name="carrier_id",
        copy=True,
    )

    _margin_not_under_100_percent = models.Constraint(
        "CHECK (margin >= -1)", "Margin cannot be lower than -100%"
    )
    _shipping_insurance_is_percentage = models.Constraint(
        "CHECK(shipping_insurance >= 0 AND shipping_insurance <= 100)",
        "The shipping insurance must be a percentage between 0 and 100.",
    )
    _max_distance_not_negative = models.Constraint(
        "CHECK (max_distance >= 0)", "The max radius cannot be negative."
    )
    delivery_cost = fields.Monetary(
        string="Cost",
        readonly=True,
        compute="_compute_delivery_cost",
        currency_field="delivery_currency_id",
    )
    delivery_currency_id = fields.Many2one(
        comodel_name="res.currency", compute="_compute_delivery_currency_id"
    )

    @api.constrains("must_have_tag_ids", "excluded_tag_ids")
    def _check_tags(self):
        for carrier in self:
            if carrier.must_have_tag_ids & carrier.excluded_tag_ids:
                raise UserError(
                    carrier.env._(
                        "Delivery method %(name)s cannot have the same tag in both Must Have Tags"
                        " and Excluded Tags.",
                        name=carrier.name,
                    )
                )

    @api.depends("delivery_type")
    def _compute_support_test_environment(self):
        for carrier in self:
            carrier.support_test_environment = carrier.delivery_type != "in_house"

    @api.depends("support_test_environment")
    def _compute_prod_environment(self):
        for carrier in self:
            carrier.prod_environment = not carrier.support_test_environment

    def _compute_weight_uom_name(self):
        self.weight_uom_name = self.env[
            "product.template"
        ]._get_weight_uom_name_from_ir_config_parameter()

    def _compute_volume_uom_name(self):
        self.volume_uom_name = self.env[
            "product.template"
        ]._get_volume_uom_name_from_ir_config_parameter()

    @api.depends("company_id.distance_unit")
    @api.depends_context("company")
    def _compute_distance_unit(self):
        for carrier in self:
            carrier.distance_unit = (carrier.company_id or self.env.company).distance_unit

    @api.depends("delivery_type")
    def _compute_can_generate_return(self):
        for carrier in self:
            carrier.can_generate_return = False

    @api.depends("delivery_type")
    def _compute_provider_icon(self):
        for carrier in self:
            carrier.provider_icon = (
                "/delivery/static/description/icon.png"
                if carrier.delivery_type == "in_house"
                else False
            )

    @api.depends("delivery_type")
    def _compute_supports_cash_on_delivery(self):
        for carrier in self:
            carrier.supports_cash_on_delivery = carrier.delivery_type == "in_house"

    @api.depends("delivery_type")
    def _compute_supports_shipping_insurance(self):
        for carrier in self:
            carrier.supports_shipping_insurance = False

    def toggle_prod_environment(self):
        for c in self:
            c.prod_environment = not c.prod_environment

    def toggle_debug(self):
        for c in self:
            c.debug_logging = not c.debug_logging

    def install_more_provider(self):
        # TODO: to check if we need to simply remove `delivery_stock_picking_batch` or if we have
        # to replace it by `stock_delivery` (with additional condition on
        # `group_stock_picking_batch` ?)
        exclude_apps = ["delivery_barcode", "delivery_stock_picking_batch", "delivery_iot"]
        return {
            "name": self.env._("Delivery Providers"),
            "res_model": "ir.module.module",
            "view_mode": "kanban,list",
            "views": [
                (self.env.ref("delivery.delivery_provider_module_kanban").id, "kanban"),
                (self.env.ref("delivery.delivery_provider_module_list").id, "list"),
            ],
            "search_view_id": [self.env.ref("delivery.delivery_provider_module_search").id],
            "domain": [
                "|",
                ["name", "in", ["delivery", "website_sale_collect"]],
                ["name", "=like", "delivery_%"],
                ["name", "not in", exclude_apps],
            ],
            "type": "ir.actions.act_window",
            "help": self.env._("""<p class="o_view_nocontent">
                    Buy Odoo Enterprise now to get more providers.
                </p>"""),
        }

    def _is_available_for_order(self, order):
        self.ensure_one()
        order.ensure_one()
        return self._match(order.partner_shipping_id, order)

    def available_carriers(self, partner, source):
        return self.filtered(lambda c: c._match(partner, source))

    def _match(self, partner, source):
        self.ensure_one()
        return (
            self._match_address(partner)
            and self._match_pricelist(source)
            and self._match_must_have_tags(source)
            and self._match_excluded_tags(source)
            and self._match_weight(source)
            and self._match_volume(source)
            and self._match_distance(partner, source)  # Last, as it may call the geolocation API
        )

    def _match_address(self, partner):
        self.ensure_one()
        if self.country_ids and partner.country_id not in self.country_ids:
            return False
        if self.state_ids and partner.state_id not in self.state_ids:
            return False
        if self.zip_prefix_ids:
            regex = re.compile(
                "|".join(["^" + zip_prefix for zip_prefix in self.zip_prefix_ids.mapped("name")])
            )
            if not partner.zip or not re.match(regex, partner.zip.upper()):
                return False
        return True

    def _match_pricelist(self, source):
        self.ensure_one()
        if not self.pricelist_ids:
            return True
        pricelist = source._get_delivery_pricelist()
        return pricelist is None or pricelist in self.pricelist_ids

    def _match_must_have_tags(self, source):
        self.ensure_one()
        if source._name == "sale.order":
            products = source.order_line.product_id
        elif source._name == "stock.picking":
            products = source.move_ids.with_prefetch().mapped("product_id")
        else:
            raise UserError(self.env._("Invalid source document type"))
        return not self.must_have_tag_ids or any(
            tag in products.all_product_tag_ids for tag in self.must_have_tag_ids
        )

    def _match_excluded_tags(self, source):
        self.ensure_one()
        if source._name == "sale.order":
            products = source.order_line.product_id
        elif source._name == "stock.picking":
            products = source.move_ids.with_prefetch().mapped("product_id")
        else:
            raise UserError(self.env._("Invalid source document type"))
        return not any(tag in products.all_product_tag_ids for tag in self.excluded_tag_ids)

    def _match_weight(self, source):
        self.ensure_one()
        if not self.max_weight:
            return True
        if source._name == "sale.order":
            total_weight = sum(
                line.product_id.weight * line.product_qty for line in source.order_line
            )
        elif source._name == "stock.picking":
            total_weight = sum(
                move.product_id.weight * move.product_qty for move in source.move_ids
            )
        else:
            raise UserError(self.env._("Invalid source document type"))
        return total_weight <= self.max_weight

    def _match_volume(self, source):
        self.ensure_one()
        if not self.max_volume:
            return True
        if source._name == "sale.order":
            total_volume = sum(
                line.product_id.volume * line.product_qty for line in source.order_line
            )
        elif source._name == "stock.picking":
            total_volume = sum(
                move.product_id.volume * move.product_qty for move in source.move_ids
            )
        else:
            raise UserError(self.env._("Invalid source document type"))
        return total_volume <= self.max_volume

    def _match_distance(self, partner, source):
        """Check that the partner is within the max radius of the source's origin address.

        Note: self.ensure_one()

        :param res.partner partner: The delivery address to check.
        :param sale.order|stock.picking source: The document being delivered.
        :return: Whether the partner is within the max radius, or the radius is not restricted.
        :rtype: bool
        """
        self.ensure_one()
        if self.delivery_type != "in_house" or not self.max_distance:
            return True

        partner_coordinates = self._get_partner_coordinates(partner)
        origin_coordinates = self._get_partner_coordinates(
            self._get_distance_origin_partner(source)
        )
        if not partner_coordinates or not origin_coordinates:
            return False  # The distance cannot be checked

        distance_km = _haversine_distance(*partner_coordinates, *origin_coordinates)
        distance_unit = (self.company_id or source.company_id or self.env.company).distance_unit
        max_distance_km = (
            self.max_distance * _KM_PER_MILE if distance_unit == "mi" else self.max_distance
        )
        return distance_km <= max_distance_km

    def _get_distance_origin_partner(self, source):
        """Return the address from which the delivery distance is measured.

        :param sale.order|stock.picking source: The document being delivered.
        :return: The origin address.
        :rtype: res.partner
        """
        return source.company_id.partner_id

    def _get_partner_coordinates(self, partner):
        """Return the coordinates of the partner, geolocating it first if needed.

        The geolocation is done silently: no notification is sent to the user, and a failure is
        only logged on the partner so that the provider is not called again until the address
        changes.

        :param res.partner partner: The partner to locate.
        :return: The latitude and longitude, or None if the partner cannot be located.
        :rtype: tuple[float, float] | None
        """
        # Unsaved partners (e.g., a public visitor's guessed address) can't store their coordinates
        partner = partner._origin.sudo()  # Customers and salespeople may not write on contacts
        if not partner:
            return None
        if partner._is_geolocalized():
            return partner.partner_latitude, partner.partner_longitude
        if partner.geo_localization_error:
            return None

        partner = partner.with_context(lang="en_US")  # The provider expects English names
        address = (
            partner.street,
            partner.zip,
            partner.city,
            partner.state_id.name,
            partner.country_id.name,
        )
        try:
            coordinates = partner._geo_localize(*address)
        except GeoCodingError as error:
            error_message = str(error)
            coordinates = None
        else:
            error_message = self.env._(
                "No match found for address: %(address)s",
                address=self.env["base.geocoder"].geo_query_address(*address),
            )
        if not coordinates:
            partner.write({
                "geo_localization_error": error_message,
                "date_localization": fields.Datetime.now(),
            })
            return None

        partner.write({
            "partner_latitude": coordinates[0],
            "partner_longitude": coordinates[1],
            "date_localization": fields.Datetime.now(),
            "should_be_geolocalized": False,
            "geo_localization_error": False,
        })
        return coordinates

    @api.onchange("integration_level")
    def _onchange_integration_level(self):
        if self.integration_level == "rate":
            self.invoice_policy = "estimated"

    @api.onchange("can_generate_return")
    def _onchange_can_generate_return(self):
        if not self.can_generate_return:
            self.return_label_on_delivery = False

    @api.onchange("return_label_on_delivery")
    def _onchange_return_label_on_delivery(self):
        if not self.return_label_on_delivery:
            self.get_return_label_from_portal = False

    @api.onchange("country_ids")
    def _onchange_country_ids(self):
        self.state_ids -= self.state_ids.filtered(
            lambda state: state._origin.id not in self.country_ids.state_ids.ids
        )
        if not self.country_ids:
            self.zip_prefix_ids = [Command.clear()]

    def write(self, vals):
        if "delivery_type" in vals:
            vals["allow_cash_on_delivery"] = False
        return super().write(vals)

    def _get_delivery_type(self):
        """Return the delivery type.

        This method needs to be overridden by a delivery method module if the delivery type is not
        stored on the field `delivery_type`.
        """
        self.ensure_one()
        return self.delivery_type

    def _apply_margins(self, price, order=False):
        self.ensure_one()
        fixed_margin_in_sale_currency = (
            self._compute_currency(order, self.fixed_margin, "company_to_pricelist")
            if order
            else self.fixed_margin
        )
        return float(price) * (1.0 + self.margin) + fixed_margin_in_sale_currency

    # -------------------------- #
    # API for external providers #
    # -------------------------- #

    def rate_shipment(self, order):
        """Compute the price of the order shipment.

        :param order: record of sale.order
        :returns: a dict with structure
          ::

            {'success': boolean,
             'price': a float,
             'error_message': a string containing an error message,
             'warning_message': a string containing a warning message}
        :rtype: dict
        """
        # TODO maybe the currency code?
        self.ensure_one()
        shipment_method_name = self._get_rate_shipment_method_name()
        if shipment_method_name.endswith("_rate_shipment") and hasattr(self, shipment_method_name):
            res = getattr(self, shipment_method_name)(order)
            # apply fiscal position
            company = self.company_id or order.company_id or self.env.company
            res["price"] = self.product_id._get_tax_included_unit_price(
                company,
                company.currency_id,
                order.date_order,
                "sale",
                fiscal_position=order.fiscal_position_id,
                product_price_unit=res["price"],
                product_currency=company.currency_id,
                document_tax_mode=order.document_tax_mode,
            )
            # apply margin on computed price
            res["price"] = order.currency_id.round(self._apply_margins(res["price"], order))
            # save the real price in case a free_over rule overide it to 0
            res["carrier_price"] = res["price"]
            # free when order is large enough
            amount_without_delivery = order._compute_amount_total_without_delivery()
            if (
                res["success"]
                and self.free_over
                and self._compute_currency(order, amount_without_delivery, "pricelist_to_company")
                >= self.amount
            ):
                res["warning_message"] = self.env._(
                    "The shipping is free since the order amount exceeds %.2f.", self.amount
                )
                res["price"] = 0.0
            return res
        return {
            "success": False,
            "price": 0.0,
            "error_message": self.env._("Error: this delivery method is not available."),
            "warning_message": False,
        }

    def _get_rate_shipment_method_name(self):
        """Return the name of the method computing the shipment rate."""
        return "%s_rate_shipment" % self.delivery_type

    def log_xml(self, xml_string, func):
        self.ensure_one()

        if self.debug_logging:
            self.env.flush_all()
            db_name = self.env.cr.dbname

            # Use a new cursor to avoid rollback that could be caused by an upper method
            try:
                db_registry = Registry(db_name)
                with db_registry.cursor() as cr:
                    env = api.Environment(cr, SUPERUSER_ID, {})
                    IrLogging = env["ir.logging"]
                    IrLogging.sudo().create({
                        "name": "delivery.carrier",
                        "type": "server",
                        "dbname": db_name,
                        "level": "DEBUG",
                        "message": xml_string,
                        "path": self.delivery_type,
                        "func": func,
                        "line": 1,
                    })
            except psycopg2.Error:
                pass

    # ------------------------------ #
    # In-house delivery type methods #
    # ------------------------------ #

    fixed_price = fields.Float(
        string="Price",
        help="Price of the delivery when no pricing rule matches.",
        compute="_compute_fixed_price",
        inverse="_set_product_fixed_price",
        store=True,
    )

    @api.depends("product_id.list_price", "product_id.product_tmpl_id.list_price")
    def _compute_fixed_price(self):
        for carrier in self:
            carrier.fixed_price = carrier.product_id.list_price

    def _set_product_fixed_price(self):
        for carrier in self:
            carrier.product_id.list_price = carrier.fixed_price

    def in_house_rate_shipment(self, order):
        carrier = self._match_address(order.partner_shipping_id) and self._match_distance(
            order.partner_shipping_id, order
        )
        if not carrier:
            return {
                "success": False,
                "price": 0.0,
                "error_message": self.env._(
                    "Error: this delivery method is not available for this address."
                ),
                "warning_message": False,
            }
        price = self._get_price_available(order)
        if price is None:
            price = order.pricelist_id._get_product_price(self.product_id, 1.0)
        else:
            price = self._compute_currency(order, price, "company_to_pricelist")
        return {"success": True, "price": price, "error_message": False, "warning_message": False}

    def _get_conversion_currencies(self, order, conversion):
        company_currency = (
            self.company_id or self.env["res.company"]._get_main_company()
        ).currency_id
        pricelist_currency = order.currency_id

        if conversion == "company_to_pricelist":
            return company_currency, pricelist_currency
        if conversion == "pricelist_to_company":
            return pricelist_currency, company_currency

    def _compute_currency(self, order, price, conversion):
        from_currency, to_currency = self._get_conversion_currencies(order, conversion)
        if from_currency.id == to_currency.id:
            return price
        return from_currency._convert(price, to_currency, order.company_id, order.date_order)

    def _get_price_available(self, order):
        self.ensure_one()
        self = self.sudo()  # noqa: PLW0642
        order = order.sudo()
        total = weight = volume = quantity = wv = 0
        for line in order.order_line:
            if line.state == "cancel":
                continue
            if not line.product_id or line.is_delivery:
                continue
            if line.product_id.type in {"service", "combo"}:
                continue
            qty = line.product_uom_id._compute_quantity(
                line.product_uom_qty, line.product_id.uom_id
            )
            weight += (line.product_id.weight or 0.0) * qty
            volume += (line.product_id.volume or 0.0) * qty
            wv += (line.product_id.weight or 0.0) * (line.product_id.volume or 0.0) * qty
            quantity += qty
        total = order._compute_amount_total_without_delivery()

        total = self._compute_currency(order, total, "pricelist_to_company")
        # weight is either,
        # 1- weight chosen by user in choose.delivery.carrier wizard passed by context
        # 2- saved weight to use on sale order
        # 3- total order line weight as fallback
        weight = self.env.context.get("order_weight") or order.shipping_weight or weight
        return self._get_price_from_picking(total, weight, volume, quantity, wv=wv)

    def _get_price_dict(self, total, weight, volume, quantity, wv=0.0):
        """Format delivery price values.

        Hook to be overridden when we need to add some field to product and use it in variable
        factor from price rules.
        """
        return {
            "price": total,
            "volume": volume,
            "weight": weight,
            "wv": wv or volume * weight,
            "quantity": quantity,
        }

    def _get_price_from_picking(self, total, weight, volume, quantity, wv=0.0):
        """Return the price of the first matching pricing rule, or `None` if no rule matches."""
        price_dict = self._get_price_dict(total, weight, volume, quantity, wv=wv)
        for line in self.price_rule_ids:
            if expr_eval(line.variable + line.operator + str(line.max_value), price_dict):
                return line.list_base_price + line.list_price * price_dict[line.variable_factor]
        return None

    @api.depends_context("wizard_currency_id")
    def _compute_delivery_currency_id(self):
        wizard_currency_id = self.env.context.get("wizard_currency_id")
        delivery_currency = self.env["res.currency"].browse(wizard_currency_id)
        for carrier in self:
            carrier.delivery_currency_id = delivery_currency

    @api.depends("delivery_currency_id")
    @api.depends_context("carrier_prices_dumped", "formatted_display_name")
    def _compute_display_name(self):
        """Change display name for the carrier selection in SO."""
        carrier_prices_dumped = self.env.context.get("carrier_prices_dumped")
        formatted_display_name = self.env.context.get("formatted_display_name")

        super()._compute_display_name()

        if not formatted_display_name or not carrier_prices_dumped:
            return

        carrier_prices = json.loads(carrier_prices_dumped)

        for carrier in self:
            if not carrier.delivery_currency_id:
                continue

            delivery_vals = carrier_prices.get(str(carrier.id), {})

            if delivery_vals and "display_price" in delivery_vals:
                formatted_price = carrier.delivery_currency_id.format(
                    delivery_vals.get("display_price", 0.0)
                )
                carrier.display_name = f"{carrier.display_name}\t--{formatted_price}--"

    @api.depends("delivery_currency_id")
    @api.depends_context("carrier_prices_dumped")
    def _compute_delivery_cost(self):
        """Provide Cost column for the list view for carriers from SO selection."""
        carrier_prices_dumped = self.env.context.get("carrier_prices_dumped")

        if not carrier_prices_dumped:
            for carrier in self:
                carrier.delivery_cost = None
            return

        carrier_prices = json.loads(carrier_prices_dumped)

        for carrier in self:
            if not carrier.delivery_currency_id:
                continue

            delivery_vals = carrier_prices.get(str(carrier.id), {})
            carrier.delivery_cost = delivery_vals.get("display_price", 0.0)
