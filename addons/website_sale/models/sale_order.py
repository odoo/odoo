# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.http import request
from odoo.tools import float_round, format_amount
from odoo.tools.image import image_data_uri

from odoo.addons.website_sale.models.website import (
    FISCAL_POSITION_SESSION_CACHE_KEY,
    PRICELIST_SELECTED_SESSION_CACHE_KEY,
)


class SaleOrder(models.Model):
    _name = "sale.order"
    _inherit = [
        "sale.order",
        # Add global alert to the order, rendered on the checkout page.
        # Note: alerts are transient, they are cleared after being rendered.
        "website.checkout.alert.mixin",
    ]

    website_id = fields.Many2one(
        string="eCommerce Website",
        help="Website through which this order was placed for eCommerce orders.",
        comodel_name="website",
        readonly=True,
        check_company=True,
    )  # Website through which the eCommerce order is placed.

    assigned_website_id = fields.Many2one(
        string="Website",
        comodel_name="website",
        check_company=True,
        compute="_compute_assigned_website_id",
        store=True,
    )  # Mirror the website_id field or the website set manually by the user.

    cart_recovery_email_sent = fields.Boolean(string="Cart recovery email already sent")

    # Computed fields
    website_order_line = fields.One2many(
        string="Order Lines displayed on Website",
        comodel_name="sale.order.line",
        compute="_compute_website_order_line",
    )  # should not be used for computation purpose.',
    amount_delivery = fields.Monetary(
        string="Delivery Amount",
        compute="_compute_amount_delivery",
        help="Tax included or excluded depending on the website configuration.",
    )
    cart_quantity = fields.Integer(string="Cart Quantity", compute="_compute_cart_info")
    only_services = fields.Boolean(string="Only Services", compute="_compute_cart_info")
    is_abandoned_cart = fields.Boolean(
        string="Abandoned Cart", compute="_compute_abandoned_cart", search="_search_abandoned_cart"
    )
    # filter related fields
    is_rating_email_sent = fields.Boolean(string="Rating email already sent")

    # === COMPUTE METHODS ===#

    @api.depends("website_id")
    def _compute_assigned_website_id(self):
        for order in self:
            if not order.assigned_website_id:
                order.assigned_website_id = order.website_id

    @api.depends("order_line")
    def _compute_website_order_line(self):
        # group saler.order.line to prefetch all in one query
        order_lines = self.env["sale.order.line"].search_fetch([("order_id", "in", self.ids)])
        for order in self:
            order.website_order_line = order_lines.filtered(
                lambda sol: sol.order_id == order and sol._show_line_in_cart()
            )

    @api.depends("order_line.price_total", "order_line.price_subtotal")
    def _compute_amount_delivery(self):
        self.amount_delivery = 0.0
        for order in self.filtered("website_id"):
            delivery_lines = order.order_line.filtered("is_delivery")
            if order.website_id.tax_display == "tax_excluded":
                order.amount_delivery = sum(delivery_lines.mapped("price_subtotal"))
            else:
                order.amount_delivery = sum(delivery_lines.mapped("price_total"))

    @api.depends("order_line.product_uom_qty", "order_line.product_id")
    def _compute_cart_info(self):
        for order in self:
            order.cart_quantity = int(sum(order.mapped("website_order_line.product_uom_qty")))
            order.only_services = all(
                sol.product_id.type == "service" for sol in order.website_order_line
            )

    @api.depends("website_id", "date_order", "order_line", "state", "partner_id")
    def _compute_abandoned_cart(self):
        for order in self:
            # a quotation can be considered as an abandonned cart if it is linked to a website,
            # is in the 'draft' state and has an expiration date
            if order.website_id and order.state == "draft" and order.date_order:
                public_partner_id = order.website_id.user_id.partner_id
                # by default the expiration date is 1 hour if not specified on the website
                # configuration
                abandoned_delay = order.website_id.cart_abandoned_delay or 1.0
                abandoned_datetime = datetime.utcnow() - relativedelta(hours=abandoned_delay)
                order.is_abandoned_cart = bool(
                    order.date_order <= abandoned_datetime
                    and order.partner_id != public_partner_id
                    and order.order_line
                )
            else:
                order.is_abandoned_cart = False

    def _compute_require_signature(self):
        website_orders = self.filtered("website_id")
        website_orders.require_signature = False
        super(SaleOrder, self - website_orders)._compute_require_signature()

    def _compute_payment_term_id(self):
        super()._compute_payment_term_id()
        website_orders = self.filtered(lambda so: so.website_id and not so.payment_term_id)
        if not website_orders:
            return

        # Try to find a payment term even if there wasn't any set on the partner
        default_pt = self.env.ref(
            "account.account_payment_term_immediate", raise_if_not_found=False
        )
        for order in website_orders:
            if default_pt and (
                order.company_id == default_pt.company_id or not default_pt.company_id
            ):
                order.payment_term_id = default_pt
            else:
                order.payment_term_id = order.env["account.payment.term"].search(
                    [("company_id", "=", order.company_id.id)], limit=1
                )

    def _compute_pricelist_id(self):
        # Override to compute pricelists for carts using the partner's GeoIP,
        # providing a fallback in case they don't have an address set.
        if not (country_code := self.env["website"]._get_geoip_country_code()):
            return super()._compute_pricelist_id()
        if website_orders := self.filtered("website_id"):
            website_orders = website_orders.with_context(country_code=country_code)
            super(SaleOrder, website_orders)._compute_pricelist_id()
        return super(SaleOrder, self - website_orders)._compute_pricelist_id()

    def _search_abandoned_cart(self, operator, _value):
        if operator != "in":
            return NotImplemented
        website_ids = self.env["website"].search_fetch(
            [], field_names=["cart_abandoned_delay", "partner_id"]
        )
        return Domain.AND((
            Domain("state", "=", "draft"),
            Domain("order_line", "!=", False),
            Domain.OR(
                [
                    ("website_id", "=", website_id.id),
                    (
                        "date_order",
                        "<=",
                        fields.Datetime.to_string(
                            fields.Datetime.now()
                            - relativedelta(hours=website_id.cart_abandoned_delay or 1.0)
                        ),
                    ),
                    ("partner_id", "!=", website_id.partner_id.id),
                ]
                for website_id in website_ids
            ),
        ))

    def _compute_user_id(self):
        """Do not assign self.env.user as salesman for e-commerce orders.

        Leave salesman empty if no salesman is specified on partner or website.
        """
        website_orders = self.filtered("website_id")
        super(SaleOrder, self - website_orders)._compute_user_id()
        for order in website_orders:
            if order.state == "draft" and not order.env.context.get("force_user_recomputation"):
                # Do not assign any salesman to draft carts to avoid useless notifications/pings/...
                # It'll be assigned on confirmation (see action_confirm)
                continue
            if not order.user_id:
                order.user_id = (
                    order.website_id.salesperson_id
                    or order.partner_id.user_id.id
                    or order.partner_id.parent_id.user_id.id
                )

    @api.depends("website_id")
    def _compute_journal_id(self):
        website_orders = self.filtered(lambda order: order.website_id and not order.journal_id)
        for order in website_orders:
            order.journal_id = order.website_id.journal_id
        super(SaleOrder, self - website_orders)._compute_journal_id()

    def _default_team_id(self):
        return super()._default_team_id() or self.website_id.salesteam_id.id

    # === CRUD METHODS ===#

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("website_id"):
                website = self.env["website"].browse(vals["website_id"])
                if "company_id" in vals:
                    company = self.env["res.company"].browse(vals["company_id"])
                    if website.company_id.id != company.id:
                        raise ValueError(
                            self.env._(
                                "The company of the website you are trying to sell from"
                                " (%(website_company)s) is different than the one you want to use"
                                " (%(company)s)",
                                website_company=website.company_id.name,
                                company=company.name,
                            )
                        )
                else:
                    vals["company_id"] = website.company_id.id
        return super().create(vals_list)

    # === ACTION METHODS ===#

    def action_preview_sale_order(self):
        action = super().action_preview_sale_order()
        if action["url"].startswith("/"):
            # URL should always be relative, safety check
            action["url"] = f"/@{action['url']}"
        return action

    def action_recovery_email_send(self):
        for order in self:
            order._portal_ensure_token()
        composer_form_view_id = self.env.ref("mail.email_compose_message_wizard_form").id

        template_id = self._get_cart_recovery_template().id

        return {
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "mail.compose.message",
            "view_id": composer_form_view_id,
            "target": "new",
            "context": {
                "default_composition_mode": "mass_mail" if len(self.ids) > 1 else "comment",
                "default_res_ids": self.ids,
                "default_model": "sale.order",
                "default_template_id": template_id,
                "website_sale_send_recovery_email": True,
                # Already shown in the header (see `_notify_get_recipients_groups`)
                "hide_recovery_button": True,
            },
        }

    def _get_cart_recovery_template(self):
        """Return the cart recovery template record for a set of orders.

        If they all belong to the same website, we return the website-specific template;
        otherwise we return the default template.
        If the default is not found, the empty ['mail.template'] is returned.
        """
        websites = self.mapped("website_id")
        template = websites.cart_recovery_mail_template_id if len(websites) == 1 else False
        template = template or self.env.ref(
            "website_sale.mail_template_sale_cart_recovery", raise_if_not_found=False
        )
        return template or self.env["mail.template"]

    # === BUSINESS METHODS ===#

    def _get_non_delivery_lines(self):
        """Exclude delivery-related lines."""
        return self.order_line.filtered(lambda line: not line.is_delivery)

    def _get_update_prices_lines(self):
        """Exclude donation lines from pricelist recomputation."""
        return super()._get_update_prices_lines().filtered(lambda line: not line.is_donation)

    def _get_amount_total_excluding_delivery(self):
        return sum(self._get_non_delivery_lines().mapped("price_total"))

    def _get_order_tracking_info(self):
        """Return base GA4 tracking payload for cart, payment, and purchase events.

        :rtype: dict
        """
        self.ensure_one()
        return {
            "currency": self.currency_id.name,
            "value": self.currency_id.round(
                sum(line.price_subtotal for line in self._get_order_tracking_lines())
            ),
            "items": self._get_order_tracking_items(),
        }

    def _get_order_tracking_items(self):
        """Return GA4 items array for an order.

        :rtype: list[dict]
        """
        self.ensure_one()
        items = []
        for line in self._get_order_tracking_lines():
            tracking_data = self._get_order_line_tracking_data(line)
            items.append({**tracking_data, "quantity": line.product_uom_qty})
        return items

    def _get_order_tracking_lines(self):
        """Return order lines to include in GA4 tracking payloads.

        :rtype: sale.order.line recordset
        """
        self.ensure_one()
        return self.order_line.filtered(lambda line: not line.is_delivery and line.product_id)

    def _get_order_line_tracking_data(self, line):
        """Build a GA4 tracking dict for a single order line.

        :param line: a `sale.order.line` record
        :rtype: dict
        """
        price_unit_taxexcl = line.tax_ids.compute_all(
            line.price_unit,
            currency=line.currency_id,
            quantity=1,
            product=line.product_id,
            partner=line.order_id.partner_id,
        )["total_excluded"]
        return line.product_id.product_tmpl_id._get_google_analytics_data(
            line.product_id,
            {
                "combination": line.product_id.product_template_attribute_value_ids
                | line.product_no_variant_attribute_value_ids,
                "display_name": line.product_id.with_context(
                    display_default_code=False
                ).display_name,
                "currency": line.currency_id,
                "price": line.price_reduce_taxexcl,
                "list_price": price_unit_taxexcl,
            },
        )

    def _get_cart_lines_tracking_info(self, line_ids, added_qty_per_line=None):
        """Get GA4 tracking data for specific cart lines with delta quantities.

        :param list[int] line_ids: The ids of the lines to track.
        :param dict added_qty_per_line: Delta quantities per line id (can be negative).
        :rtype: list[dict]
        """
        self.ensure_one()
        added_qty_per_line = added_qty_per_line or {}
        lines = self.env["sale.order.line"].browse(line_ids)
        result = []
        for line in lines:
            delta = added_qty_per_line.get(line.id, line.product_uom_qty)
            if not delta:
                continue
            tracking_data = self._get_order_line_tracking_data(line)
            # delta_quantity: used by tracking.js to route add_to_cart (positive)
            # vs remove_from_cart (negative) events, stripped before reaching GA4.
            result.append({
                **tracking_data,
                "quantity": abs(delta),
                "delta_quantity": delta,
                "subtotal": line.currency_id.round(line.price_reduce_taxexcl * abs(delta)),
            })
        return result

    def _get_purchase_tracking_info(self):
        """Return GA4 tracking data for the purchase event.

        :rtype: dict
        """
        tracking_dict = {
            **self._get_order_tracking_info(),
            "transaction_id": self.name,
            "affiliation": self.website_id.name,
            "tax": self.amount_tax,
        }

        delivery_lines = self.order_line.filtered("is_delivery")
        if delivery_lines:
            tracking_dict["shipping"] = sum(delivery_lines.mapped("price_subtotal"))

        has_previous = bool(
            self
            .env["sale.order"]
            .sudo()
            .search_count(
                [
                    ("partner_id", "=", self.partner_id.id),
                    ("state", "=", "sale"),
                    ("id", "!=", self.id),
                    ("date_order", ">=", fields.Datetime.now() - relativedelta(days=540)),
                ],
                limit=1,
            )
        )
        tracking_dict["customer_type"] = "returning" if has_previous else "new"

        return tracking_dict

    def _get_confirmation_template(self):
        """Override of `sale` to use the website specific order confirmation email template if
        set."""
        self.ensure_one()

        if self.website_id and self.website_id.confirmation_email_template_id:
            return self.website_id.confirmation_email_template_id

        return super()._get_confirmation_template()

    def action_confirm(self):
        carts = self.filtered("website_id")
        if self.env.su:
            carts = carts.with_user(SUPERUSER_ID)
        # Assign the salesman to carts on confirmation, as SUPERUSER to send the
        # 'You have been assigned to SOOOO' with OdooBot (and not public/logged in user).
        carts.with_context(force_user_recomputation=True)._compute_user_id()
        return super().action_confirm()

    def _send_payment_succeeded_for_order_mail(self):
        if carts := self.filtered("website_id"):
            # Assign a salesman before sending payment confirmation mail.
            carts.with_context(force_user_recomputation=True)._compute_user_id()
        return super()._send_payment_succeeded_for_order_mail()

    @api.model
    def _get_note_url(self):
        website_id = self.env.context.get("website_id")
        if website_id:
            return self.env["website"].browse(website_id).get_base_url()
        return super()._get_note_url()

    def _needs_customer_address(self):  # noqa: PLR6301
        """Return whether we need the address details of the customer (country, street, ...).

        Orders with physical goods always require full customer address.
        Orders without goods (services only) require customer address by default to correctly
        determine fiscal position, taxes, pricelists (if based on country and geoip cannot be
        trusted).

        A dedicated system parameter can be set to False/0 to speed up the checkout process
        and skip the address requirement for services.
        """
        return not self.only_services or self.env["ir.config_parameter"].sudo().get_bool(
            "website_sale.require_billing_details_for_services", True
        )

    def _update_address(self, partner_id, fnames=None):
        if not fnames:
            return

        fpos_before = self.fiscal_position_id
        pricelist_before = self.pricelist_id

        address_vals = dict.fromkeys(fnames, partner_id)
        if "partner_id" in fnames:
            commercial_partner = self.env["res.partner"].browse(partner_id).commercial_partner_id
            address_vals.update({
                fname: self[fname].id
                for fname in ("partner_invoice_id", "partner_shipping_id")
                if fname not in fnames and self[fname].commercial_partner_id == commercial_partner
            })

        self.write(address_vals)

        fpos_changed = fpos_before != self.fiscal_position_id
        if fpos_changed:
            # Recompute taxes on fpos change
            self._recompute_taxes()

            new_fpos = self.fiscal_position_id
            request.session[FISCAL_POSITION_SESSION_CACHE_KEY] = new_fpos.id
            request.fiscal_position = new_fpos

        # If user explicitly selected a valid pricelist, we don't want to change it
        if selected_pricelist_id := request.session.get(PRICELIST_SELECTED_SESSION_CACHE_KEY):
            selected_pricelist = (
                self.env["product.pricelist"].browse(selected_pricelist_id).exists()
            )
            if (
                selected_pricelist
                and selected_pricelist._is_available_on_website(self.website_id)
                and selected_pricelist._is_available_in_country(self.partner_id.country_id.code)
            ):
                self.pricelist_id = selected_pricelist
            else:
                request.session.pop(PRICELIST_SELECTED_SESSION_CACHE_KEY, None)

        if self.pricelist_id != pricelist_before or fpos_changed:
            # Pricelist may have been recomputed by the `partner_id` field update
            # we need to recompute the prices to match the new pricelist if it changed
            self._recompute_prices()

            self.env.website._set_current_pricelist(self.pricelist_id)

        if self.carrier_id and "partner_shipping_id" in fnames and self._has_deliverable_products():
            # Update the delivery method on shipping address change.
            delivery_methods = self._get_delivery_methods()
            delivery_method = self._get_preferred_delivery_method(delivery_methods)
            self._set_delivery_method(delivery_method)

    def _cart_add(
        self, product_id: int, quantity: float = 1.0, *, uom_id: int | None = None, **kwargs
    ) -> dict:
        """Add quantity of the given product to the current sales order.

        :param product_id: product id, as a `product.product` id.
        :param quantity: the quantity to add to the cart.
        :param kwargs: Additional parameters given to deeper method calls.
        :return: values used by the cart service to give feedback to the customer.
        """
        self.ensure_one()
        self = self.with_company(self.company_id)

        self._check_not_partially_paid()  # Prevent modifying the cart if it's partially paid

        product = self.env["product.product"].browse(product_id)
        if not uom_id or not product._has_multiple_uoms():
            # Fall back on product uom if uom is not specified or if multi-uom is not
            # allowed/supported for that product.
            uom_id = product._get_main_uom().id  # type: ignore
        elif uom_id not in product._get_available_uoms().ids:
            raise ValidationError(
                self.env._("This product is not available (anymore) in this unit of measure.")
            )

        selected_combo_item_qty = kwargs.get("selected_combo_item_qty") or 1

        if existing_sol := self._cart_find_product_line(product_id, uom_id=uom_id, **kwargs)[:1]:
            # If a matching line is found, update the existing line instead.
            return self._cart_update_line_quantity(
                line_id=existing_sol.id,  # type: ignore
                quantity=existing_sol.product_uom_qty + quantity * selected_combo_item_qty,
                **kwargs,
            )

        verified_qty, warning = self._verify_updated_quantity(
            self.env["sale.order.line"],
            product_id,
            quantity * selected_combo_item_qty,
            uom_id,
            **kwargs,
        )
        quantity = int(verified_qty // selected_combo_item_qty)

        order_line = self._create_new_cart_line(product_id, quantity, uom_id, **kwargs)

        # NOTE: the provided product_id should not be given after `_create_new_cart_line` call as it
        # could be different from the line's product_id (see variant generation logic in
        # `_prepare_order_line_values`).

        if not self.env.context.get("skip_cart_verification"):
            self._verify_cart_after_update()

        return {
            "added_qty": quantity * kwargs.get("selected_combo_item_qty", 1),
            "line_id": order_line.id,
            "quantity": quantity,
            "warning": warning,
            "tracking_info": (
                self._get_cart_lines_tracking_info(
                    [order_line.id] if order_line else [],
                    {order_line.id: quantity} if order_line else {},
                )
                if self.website_id.google_analytics_key
                else []
            ),
        }

    def _cart_find_product_line(
        self,
        product_id,
        uom_id,
        linked_line_id=False,
        no_variant_attribute_value_ids=None,
        **_kwargs,
    ):
        """Find the cart line matching the given parameters.

        Custom attributes won't be matched (but no_variant & dynamic ones will be)

        :param int product_id: the product being added/removed, as a `product.product` id
        :param int linked_line_id: optional, the parent line (for optional products), as a
            `sale.order.line` id
        :param list optional_product_ids: optional, the optional products of the line, as a list
            of `product.product` ids
        :param list no_variant_attribute_value_ids: list of `product.template.attribute.value` ids
            whose attribute is configured as `no_variant`
        :param dict kwargs: unused parameters, maybe used in overrides or other cart update methods
        :return: matching order lines in the cart, if any
        :rtype: `sale.order.line` recordset
        """
        self.ensure_one()
        if not self.order_line:
            return self.env["sale.order.line"]

        product = self.env["product.product"].browse(product_id)
        if product._is_donation():
            return self.env["sale.order.line"]

        if product.type == "combo":
            return self.env["sale.order.line"]

        # A product with a custom value selected is never merged into an existing line, even if no
        # text was typed
        combination = product.product_tmpl_id._get_closest_possible_combination(
            product.product_template_attribute_value_ids
            | self.env["product.template.attribute.value"].browse(no_variant_attribute_value_ids)
        )
        if combination.filtered("is_custom"):
            return self.env["sale.order.line"]

        domain = [
            ("product_id", "=", product_id),
            ("product_uom_id", "=", uom_id),
            ("product_custom_attribute_value_ids", "=", False),
            ("linked_line_id", "=", linked_line_id),
            ("combo_item_id", "=", False),
        ]

        filtered_sol = self.order_line.filtered_domain(domain)
        if not filtered_sol:
            return self.env["sale.order.line"]

        has_configurable_no_variant_attributes = any(
            len(line.value_ids) > 1 or line.attribute_id.display_type == "multi"
            for line in product.attribute_line_ids
            if line.attribute_id.create_variant == "no_variant"
        )
        if has_configurable_no_variant_attributes:
            filtered_sol = filtered_sol.filtered(
                lambda sol: (
                    sol.product_no_variant_attribute_value_ids.ids == no_variant_attribute_value_ids
                )
            )

        return filtered_sol

    def _cart_update_line_quantity(self, line_id: int, quantity: float, **kwargs) -> dict:
        """Update the quantity of a given line of the cart.

        :param line_id: line id, as a `sale.order.line` id.
        :param quantity: the updated quantity of the line.
        :param kwargs: Additional parameters given to deeper method calls.
        :return: values used by the cart service to give feedback to the customer.
        """
        if self:
            self.ensure_one()

        self = self.with_company(self.company_id)  # noqa: PLW0642

        if not (order_line := self.order_line.filtered(lambda sol: sol.id == line_id)):
            # If the line isn't found because of wrong parameters, or because the user updated
            # the cart in other tabs, a warning will be returned.
            # Note that if the cart is empty, the zero cart_quantity will trigger a page reload
            # and this warning won't be shown.
            return {
                "warning": self.env._(
                    "We weren't able to update your cart. Please refresh your page before trying"
                    " again."
                )
            }

        if quantity > 0:
            quantity, warning = self._verify_updated_quantity(
                order_line,
                order_line.product_id.id,
                quantity,
                uom_id=order_line.product_uom_id.id,
                **kwargs,
            )
        else:
            # If the line will be removed anyway, there is no need to verify
            # the requested quantity update.
            warning = ""

        old_qty = order_line.product_uom_qty
        added_qty = quantity - old_qty  # new_qty - old_qty

        # Capture tracking before deletion since the line will no longer exist after.
        if quantity <= 0:
            tracking_info = (
                self._get_cart_lines_tracking_info(
                    [order_line.id], {order_line.id: -order_line.product_uom_qty}
                )
                if self.website_id.google_analytics_key
                else []
            )

        order_line, combo_warning = self._cart_update_order_line(order_line, quantity, **kwargs)
        warning = warning or combo_warning
        if order_line:
            # A combo line's quantity may have been further reduced by `_cart_update_order_line`
            # (e.g. one of its items ran out of stock): reflect the real, final quantity.
            quantity = order_line.product_uom_qty
            added_qty = quantity - old_qty
        if not self.env.context.get("skip_cart_verification"):
            self._verify_cart_after_update()

        if quantity > 0:
            tracking_info = (
                self._get_cart_lines_tracking_info([order_line.id], {order_line.id: added_qty})
                if self.website_id.google_analytics_key
                else []
            )

        return {
            "added_qty": added_qty,
            "line_id": order_line.id,
            "quantity": quantity,
            "warning": warning,
            "tracking_info": tracking_info,
        }

    # hook to be overridden
    def _verify_updated_quantity(self, order_line, product_id, new_qty, uom_id, **kwargs):  # noqa: ARG002
        self.ensure_one()
        if order_line and order_line.product_type == "combo":
            return self._verify_updated_combo_quantity(order_line, new_qty, **kwargs)

        product = self.env["product.product"].browse(product_id)
        uom = self.env["uom.uom"].browse(uom_id)

        # Update new_qty to respect the minimum quantity constraint
        new_qty = max(
            new_qty, self._get_remaining_minimum_qty(product, exclude_line=order_line, uom=uom)
        )

        if product.is_storable and not product.allow_out_of_stock_order:
            product_qty_in_cart, available_qty = self._get_cart_and_free_qty(product)

            # Convert cart and available quantities to the requested uom
            product_uom = product.uom_id
            product_qty_in_cart = product_uom._compute_quantity(product_qty_in_cart, uom)
            available_qty = product_uom._compute_quantity(available_qty, uom, round=False)
            available_qty = float_round(available_qty, precision_digits=0, rounding_method="DOWN")

            if product.minimum_quantity:
                min_qty = self._get_remaining_minimum_qty(
                    product, exclude_line=self._get_common_product_lines(product.id), uom=uom
                )
                if available_qty < min_qty:
                    if order_line:
                        warning = self.env._(
                            "Some products became unavailable and your cart has been updated."
                            " We're sorry for the inconvenience."
                        )
                    else:
                        warning = self.env._(
                            "%(product_name)s was not added to your cart because it is"
                            " unavailable.",
                            product_name=product.display_name,
                        )
                    return 0, warning

            old_qty = order_line.product_uom_qty if order_line else 0
            added_qty = new_qty - old_qty
            total_cart_qty = product_qty_in_cart + added_qty
            if available_qty < total_cart_qty:
                allowed_line_qty = available_qty - (product_qty_in_cart - old_qty)
                if allowed_line_qty > 0:

                    def format_qty(qty):
                        return int(qty) if float(qty).is_integer() else qty

                    if order_line:
                        warning = order_line._get_shop_warning_stock(total_cart_qty, available_qty)
                    else:
                        warning = self.env._(
                            "You requested %(qty)g %(product_name)s,"
                            " but only %(avl_qty)g are available in stock.",
                            qty=total_cart_qty,
                            product_name=product.display_name,
                            avl_qty=available_qty,
                        )
                elif order_line:
                    # Line will be deleted
                    warning = self.env._(
                        "Some products became unavailable and your cart has been updated. We're"
                        " sorry for the inconvenience."
                    )
                else:
                    warning = self.env._(
                        "%(product_name)s was not added to your cart because it is unavailable.",
                        product_name=product.display_name,
                    )
                return allowed_line_qty, warning
        return new_qty, ""

    def _verify_updated_combo_quantity(self, order_line, new_qty, **kwargs):
        """Verify the updated quantity of a combo product line.

        A combo product and its items should scale by the same combo count (by design). If the
        requested quantity isn't available for one or more combo items, the combo count is
        lowered to the maximum available quantity of the combo item with the least availability.

        :param order_line: The combo product line, as a `sale.order.line` record.
        :param float new_qty: The requested combo count.
        :return: The achievable combo count, and the warning to show (if any).
        :rtype: tuple(float, str)
        """
        combo_item_lines = order_line.linked_line_ids.filtered("combo_item_id")
        if not combo_item_lines:
            return new_qty, ""

        combo_qty = new_qty
        warning = ""
        for item_line in combo_item_lines:
            target_child_qty = new_qty * item_line.selected_combo_item_qty
            if target_child_qty == item_line.product_uom_qty:
                continue
            combo_item_qty, item_warning = self._verify_updated_quantity(
                item_line,
                item_line.product_id.id,
                target_child_qty,
                uom_id=item_line.product_uom_id.id,
                **kwargs,
            )
            warning = warning or item_warning
            max_possible_combos = int(combo_item_qty // item_line.selected_combo_item_qty)
            combo_qty = min(combo_qty, max_possible_combos)
        return combo_qty, warning

    def _cart_update_order_line(self, order_line, quantity, **kwargs):
        self.ensure_one()
        order_line.ensure_one()

        if quantity <= 0:
            # Remove zero or negative lines
            order_line.unlink()
            return self.env["sale.order.line"], ""

        # Update existing line
        update_values = self._prepare_order_line_update_values(order_line, quantity, **kwargs)
        if update_values:
            combo_item_lines = order_line.linked_line_ids.filtered("combo_item_id")
            if (
                order_line.product_type == "combo"
                and combo_item_lines
                and "product_uom_qty" in update_values
            ):
                # A combo product and its items should scale by the same combo count (by design,
                # each item line's own quantity being that count times its `selected_combo_item_qty`
                # multiplier). The combo count was already clamped to what's achievable by
                # `_verify_updated_quantity` (called upstream, in `_cart_update_line_quantity`);
                # propagate it to the combo item lines.
                for item_line in combo_item_lines:
                    final_child_qty = quantity * item_line.selected_combo_item_qty
                    if final_child_qty != item_line.product_uom_qty:
                        self.with_context(skip_cart_verification=True)._cart_update_line_quantity(
                            line_id=item_line.id, quantity=final_child_qty
                        )

            order_line.write(update_values)

            order_line._check_validity()

        return order_line, ""

    def _prepare_order_line_update_values(self, order_line, quantity, **_kwargs):
        self.ensure_one()
        values = {}

        if quantity != order_line.product_uom_qty:
            values["product_uom_qty"] = quantity

        return values

    def _create_new_cart_line(self, product_id, quantity, uom_id, **kwargs):
        if quantity <= 0.0:
            return self.env["sale.order.line"]

        line = self.env["sale.order.line"].create(
            self._prepare_order_line_values(product_id, quantity, uom_id, **kwargs)
        )

        # The validity of a combo product line can only be checked after creating all of its combo
        # item lines.
        if line.product_type != "combo":
            line._check_validity()

        return line

    def _prepare_order_line_values(
        self,
        product_id,
        quantity,
        uom_id,
        *,
        linked_line_id=False,
        no_variant_attribute_value_ids=None,
        product_custom_attribute_values=None,
        combo_item_id=None,
        selected_combo_item_qty=None,
        donation_amount=None,
        **_kwargs,
    ):
        self.ensure_one()
        product = self.env["product.product"].browse(product_id)

        no_variant_attribute_values = product.env["product.template.attribute.value"].browse(
            no_variant_attribute_value_ids
        )
        received_combination = (
            product.product_template_attribute_value_ids | no_variant_attribute_values
        )
        product_template = product.product_tmpl_id

        # handle all cases where incorrect or incomplete data are received
        combination = product_template._get_closest_possible_combination(received_combination)

        # get or create (if dynamic) the correct variant
        product = product_template._create_product_variant(combination)

        if not product:
            raise UserError(
                self.env._(
                    "The given combination does not exist therefore it cannot be added to cart."
                )
            )

        if linked_line_id and linked_line_id not in self.order_line.ids:
            # Make sure the provided parent line belongs to the current order.
            raise UserError(self.env._("Invalid request parameters."))

        values = {
            "product_id": product.id,
            "product_uom_id": uom_id or product.uom_id.id,
            "order_id": self.id,
            "linked_line_id": linked_line_id,
            "combo_item_id": combo_item_id,
        }
        # `selected_combo_item_qty` is only meaningful for combo items: ignore it otherwise, so a
        # stray value can't inflate the quantity of an unrelated product line.
        if combo_item_id:
            values["selected_combo_item_qty"] = selected_combo_item_qty
            values["product_uom_qty"] = quantity * (selected_combo_item_qty or 1)
        else:
            values["product_uom_qty"] = quantity
        # Set price_unit with the user-selected donation amount
        if product._is_donation() and donation_amount is not None:
            values["price_unit"] = max(float(donation_amount), 1)

        # add no_variant attributes that were not received
        no_variant_attribute_values |= combination.filtered(
            lambda ptav: ptav.attribute_id.create_variant == "no_variant"
        )

        if no_variant_attribute_values:
            values["product_no_variant_attribute_value_ids"] = [
                Command.set(no_variant_attribute_values.ids)
            ]

        # Ignore the custom values left empty
        custom_values = [
            custom_value
            for custom_value in product_custom_attribute_values or []
            if (custom_value.get("custom_value") or "").strip()
        ]

        if custom_values:
            values["product_custom_attribute_value_ids"] = [
                fields.Command.create({
                    "custom_product_template_attribute_value_id": custom_value[
                        "custom_product_template_attribute_value_id"
                    ],
                    "custom_value": custom_value["custom_value"],
                })
                for custom_value in custom_values
            ]

        return values

    def _check_combo_quantities(self, line) -> str:  # noqa: PLR6301
        """Ensure all combo item lines have the same quantity.

        :returns: A reason if the combo quantities had to be updated; otherwise an empty string.
        """
        # Ensure all combo lines have the same quantity
        if not (combo_lines := line.linked_line_ids):
            return ""

        available_combo_quantity = min(
            int(combo_line.product_uom_qty // (combo_line.selected_combo_item_qty or 1))
            for combo_line in combo_lines
        )
        if available_combo_quantity < line.product_uom_qty:
            reason = line._get_shop_warning_stock(line.product_uom_qty, available_combo_quantity)
            line.product_uom_qty = available_combo_quantity
            for combo_line in combo_lines:
                combo_line.product_uom_qty = available_combo_quantity * (
                    combo_line.selected_combo_item_qty or 1
                )
            return reason

        return ""

    def _verify_cart_after_update(self):
        """Global checks on the cart after updates.

        Called from controllers to ensure it's only done once by request (combos,
        optional products, ...).
        """
        if self.only_services:
            self._remove_delivery_line()
        elif self.carrier_id:
            # Recompute the delivery rate.
            rate = self.carrier_id.rate_shipment(self)
            if rate["success"]:
                self.order_line.filtered("is_delivery").price_unit = rate["price"]
            else:
                self._remove_delivery_line()

        if request:
            request.session["website_sale_cart_quantity"] = self.cart_quantity

    def _cleanup_cart(self, *, force_update_checks=False):
        """Check the cart content and clear the lines that are no longer valid.

        :param bool force_update_checks: Whether to run the post-update checks even if no line
            was removed, e.g. on a revived cart.
        :rtype: None
        """
        self.ensure_one()
        invalid_lines = self.order_line.filtered(lambda sol: sol._is_invalid_line())
        invalid_lines.unlink()

        if invalid_lines or force_update_checks:
            self._verify_cart_after_update()

    def _cart_accessories(self):
        """Suggest accessories based on 'Accessory Products' of products in cart.

        They are ordered like the cart lines, so that the list stays stable when it is loaded
        again after the cart changed.
        """
        product_ids = set(self.website_order_line.product_id.ids)
        all_accessory_products = self.env["product.product"]
        for line in self.website_order_line.filtered("product_id"):
            accessory_products = line.product_id.product_tmpl_id._get_website_accessory_product()
            if accessory_products:
                # Do not read ptavs if there is no accessory products to filter
                all_accessory_products |= accessory_products.filtered(
                    lambda product: (
                        product.id not in product_ids
                        and product._website_show_quick_add()
                        and product.filtered_domain(
                            self.env["product.product"]._check_company_domain(line.company_id)
                        )
                        and product._is_variant_possible()
                    )
                )

        return all_accessory_products

    def _prepare_invoice(self):
        res = super()._prepare_invoice()
        res["website_id"] = self.website_id.id
        return res

    def _cart_recovery_email_send(self):
        """Send the cart recovery email on the current recordset,
        making sure that the portal token exists to avoid broken links, and marking the email as
        sent.
        Similar method to action_recovery_email_send, made to be called in automation rules.
        Contrary to the former, it will use the website-specific template for each order."""
        sent_orders = self.env["sale.order"]
        for template, orders in self.grouped(
            lambda order: order._get_cart_recovery_template()
        ).items():
            if template:
                for order in orders:
                    order._portal_ensure_token()
                template.send_mail_batch(orders.ids)
                sent_orders += orders
        sent_orders.write({"cart_recovery_email_sent": True})

    def _message_mail_after_hook(self, mails):
        # After sending recovery cart emails, update orders to avoid sending it again
        if self.env.context.get("website_sale_send_recovery_email"):
            self.filtered_domain([
                ("cart_recovery_email_sent", "=", False),
                ("is_abandoned_cart", "=", True),
            ]).cart_recovery_email_sent = True
        return super()._message_mail_after_hook(mails)

    def _message_post_after_hook(self, message):
        # After sending recovery cart emails, update orders to avoid sending it again
        if self.env.context.get("website_sale_send_recovery_email"):
            self.cart_recovery_email_sent = True
        return super()._message_post_after_hook(message)

    def _notify_get_recipients_groups(self, message, model_description):
        # In case of cart recovery email, update link to redirect directly
        # to the cart (like ``mail_template_sale_cart_recovery`` template).
        groups = super()._notify_get_recipients_groups(message, model_description)
        if not self:
            return groups

        self.ensure_one()
        customer_portal_group = next(
            (group for group in groups if group[0] == "portal_customer"), None
        )
        if customer_portal_group:
            access_opt = customer_portal_group[2].setdefault("button_access", {})
            if self.env.context.get("website_sale_send_recovery_email"):
                access_opt["title"] = self.env._("Resume Order")
                access_opt["url"] = (
                    f"{self.get_base_url()}/shop/cart?id={self.id}&access_token={self.access_token}"
                )
        return groups

    def _is_reorder_allowed(self):
        self.ensure_one()
        return self.state == "sale" and any(
            line._is_reorder_allowed() for line in self.order_line if line.product_id
        )

    def _filter_can_send_abandoned_cart_followup(self):
        self.website_id.ensure_one()
        abandoned_datetime = datetime.utcnow() - relativedelta(
            hours=self.website_id.cart_abandoned_delay
        )

        sales_after_abandoned_date = self.env["sale.order"].search([
            ("state", "=", "sale"),
            ("partner_id", "in", self.partner_id.ids),
            ("create_date", ">=", abandoned_datetime),
            ("website_id", "=", self.website_id.id),
        ])
        latest_create_date_per_partner = {}
        for sale in self:
            if sale.partner_id not in latest_create_date_per_partner:
                latest_create_date_per_partner[sale.partner_id] = sale.create_date
            else:
                latest_create_date_per_partner[sale.partner_id] = max(
                    latest_create_date_per_partner[sale.partner_id], sale.create_date
                )
        has_later_sale_order = {}
        for sale in sales_after_abandoned_date:
            if has_later_sale_order.get(sale.partner_id):
                continue
            has_later_sale_order[sale.partner_id] = (
                latest_create_date_per_partner[sale.partner_id] <= sale.date_order
            )

        # Customer needs to be signed in otherwise the mail address is not known.
        # We therefore consider only sales with a known mail address.

        # If a payment processing error occurred when the customer tried to complete their checkout,
        # then the email won't be sent.

        # If all the products in the checkout are free, and the customer does not visit the shipping
        # page to add a shipping fee or the shipping fee is also free, then the email won't be sent.

        # If a potential customer creates one or more abandoned sale order and then completes a sale
        # order before the recovery email gets sent, then the email won't be sent.

        return self.filtered(
            lambda abandoned_sale_order: (
                not any(
                    transaction.sudo().state == "error"
                    for transaction in abandoned_sale_order.transaction_ids
                )
                and any(
                    not line.currency_id.is_zero(line.price_unit)
                    for line in abandoned_sale_order.order_line
                )
                and not has_later_sale_order.get(abandoned_sale_order.partner_id)
                and abandoned_sale_order._all_product_available()
            )
        )

    def _has_deliverable_products(self):
        """Return whether the order has lines with products that should be delivered.

        :return: Whether the order has deliverable products.
        :rtype: bool
        """
        return bool(self.order_line.product_id) and not self.only_services

    def _get_checkout_delivery_address(self):
        """Return the address to select in the delivery address list of the checkout.

        :return: The delivery address to select.
        :rtype: res.partner
        """
        return self.partner_shipping_id

    def _get_preferred_delivery_method(self, available_delivery_methods):
        """Get the preferred delivery method based on available delivery methods for the order.

        The preferred delivery method is selected as follows:

        1. The one that is already set if it is compatible.
        2. The default one if compatible.
        3. The first compatible one.

        :param delivery.carrier available_delivery_methods: The available delivery methods for
               the order.
        :return: The preferred delivery method for the order.
        :rtype: delivery.carrier
        """
        self.ensure_one()

        delivery_method = self.carrier_id
        if available_delivery_methods and delivery_method not in available_delivery_methods:
            if self.partner_shipping_id.property_delivery_carrier_id in available_delivery_methods:
                delivery_method = self.partner_shipping_id.property_delivery_carrier_id
            else:
                delivery_method = available_delivery_methods[0]
        return delivery_method

    def _set_delivery_method(self, delivery_method, rate=None):
        """Set the delivery method on the order and create a delivery line if the shipment rate can
         be retrieved.

        :param delivery.carrier delivery_method: The delivery_method to set on the order.
        :param dict rate: The rate of the delivery method.
        :return: None
        """
        self.ensure_one()

        self._remove_delivery_line()
        if not delivery_method or not self._has_deliverable_products():
            return

        rate = rate or delivery_method.rate_shipment(self)
        if rate.get("success"):
            self.set_delivery_line(delivery_method, rate["price"])
            self._set_estimated_commitment_date()

    def _set_estimated_commitment_date(self):
        """Set the commitment date to the first date that the delivery method can deliver on.

        A date already set is kept if the delivery method still offers it. The commitment date is
        left untouched when the delivery method has no estimated delivery, and reset when it has one
        but gives no estimation.

        :return: None
        """
        self.ensure_one()
        if self.carrier_id.delivery_estimate_mode == "none":
            return
        if delivery_estimate_dates := self.carrier_id._get_delivery_estimate_dates(order=self):
            if (
                not self.commitment_date
                or self.commitment_date.date().isoformat() not in delivery_estimate_dates
            ):
                self.commitment_date = delivery_estimate_dates[0]
        else:
            self.commitment_date = None

    def _get_delivery_methods(self):
        # searching on website_published will also search for available website (_search method on
        # computed field)
        return (
            self
            .env["delivery.carrier"]
            .sudo()
            .search([
                ("website_published", "=", True),
                *self.env["delivery.carrier"]._check_company_domain(self.company_id),
            ])
            .filtered(lambda carrier: carrier._is_available_for_order(self))
        )

    @api.model
    def _cron_send_order_rating_emails(self):
        """Send rating request emails to customers a few days after order."""
        today = fields.Date.today()
        # Find websites with rating emails enabled and email template configured.
        websites = self.env["website"].search([
            ("send_order_rating_emails", "=", True),
            ("rating_email_template_id", "!=", False),
        ])
        if not websites:
            return

        orders_to_process = self.env["sale.order"]
        # Calculate total orders to process
        for website in websites:
            date_threshold = today - timedelta(days=max(0, website.rating_email_delay))
            orders_to_process |= self.search([
                ("state", "=", "sale"),
                ("date_order", ">", date_threshold - timedelta(days=1)),
                ("date_order", "<=", date_threshold),
                ("is_rating_email_sent", "=", False),
                ("website_id", "=", website.id),
            ])

        self.env["ir.cron"]._commit_progress(remaining=len(orders_to_process))
        for order in orders_to_process:
            # Send request rating emails.
            order.website_id.rating_email_template_id.send_mail(order.id)

            order.is_rating_email_sent = True
            self.env["ir.cron"]._commit_progress(processed=1)

    # === TOOLING ===#

    def get_base_url(self):
        if not self:
            return super().get_base_url()
        self.ensure_one()
        if self.sudo().assigned_website_id.domain:
            return self.sudo().assigned_website_id.domain
        return super().get_base_url()

    def _filter_product_documents(self, documents):
        docs = documents.filtered(
            lambda document: document.attached_on_sale == "shown_on_product_page"
        )
        return docs | super()._filter_product_documents(documents)

    def _is_anonymous_cart(self):
        """Return whether the cart was created by the public user and no address was added yet.

        Note: `self.ensure_one()`

        :return: Whether the cart is anonymous.
        :rtype: bool
        """
        self.ensure_one()
        return self.partner_id.id == self.env.website.user_id.sudo().partner_id.id

    def _get_lang(self):
        res = super()._get_lang()

        if self.website_id and request and request.is_frontend:
            # Use request lang as cart lang if request comes from frontend
            return request.env.lang

        return res

    def _is_cart_ready_for_checkout(self):
        """Whether the cart is ready to proceed to the checkout "Address" step: `/shop/checkout`.

        This method performs the necessary validations and may add user-facing messages
        via `_add_alert` to help the customer correct the cart (for example: empty cart).

        Note: `self.ensure_one()`.

        :return: True if the cart can proceed to the Address step (and beyond); False to block
            progression.
        :rtype: bool
        """
        self.ensure_one()

        # Check that the cart does not contain products forbidden to be sold on the website.
        if prevented_sale_lines := self._get_prevented_sale_lines():
            # During checkout, the pricelist might change once the customer fills in their address.
            prevented_sale_lines._add_danger_alert(
                self.env._("This product is not available for purchase in your country.")
            )
            self._add_blocking_alert(
                self.env._(
                    "Some products in your cart are not available for purchase in your country."
                    " Please remove them or contact us."
                )
            )
            return False

        # Products may have become unsellable since they were added to the cart,
        # the cart page removes their lines.
        if any(line._is_invalid_line() for line in self.order_line):
            self._add_warning_alert(
                self.env._(
                    "Some products are no longer available and have been removed from your cart."
                )
            )
            return False

        if not self._has_deliverable_products():
            # Empty cart => block the customer
            return any(line for line in self.order_line if not line.is_delivery)

        # Uses list comprehension to ensure all products are checked and potential alerts are saved.
        if not all([sol._check_availability() for sol in self.order_line]):  # noqa: C419
            self._add_warning_alert(
                self.env._("Unfortunately, there is no longer enough stock to fulfill your order.")
            )
            return False

        # Uses list comprehension to ensure all products are checked and potential alerts are saved.
        if not all([sol._check_minimum_qty() for sol in self.order_line]):  # noqa: C419
            self._add_warning_alert(
                self.env._(
                    "Some products don't meet the minimum quantity required to be purchased."
                )
            )
            return False

        return True

    def _is_cart_ready_for_payment(self):
        """Whether the cart is ready to be confirmed and proceed to the checkout "Payment" step:
        `/shop/payment`.

        This method performs the necessary validations and may add user-facing messages
        via `_add_alert` to help the customer correct the cart (for example: no delivery method
        selected).

        Note: `self.ensure_one()`.

        :return: True if the cart can proceed to the Payment step (and beyond); False to block
            progression.
        :rtype: bool
        """
        self.ensure_one()

        if self._has_deliverable_products():
            return self._is_cart_ready_for_delivery()

        return True

    def _is_cart_ready_for_delivery(self):
        """Whether the cart is ready to be delivered. This hook is called post /shop/checkout."""
        if not self.carrier_id:
            self._add_blocking_alert(self.env._("No delivery method is selected."))
            return False

        if self.carrier_id not in self._get_delivery_methods():
            self._add_blocking_alert(
                self.env._(
                    "Unfortunately, the delivery method that you selected is no longer available."
                    " Please update your choice. We apologize for any inconvenience."
                )
            )
            return False

        return True

    def _get_prevented_sale_lines(self):
        """Return the cart lines the website forbids to sell.

        :rtype: sale.order.line
        """
        self.ensure_one()
        if not self.website_id.prevent_sale:
            return self.env["sale.order.line"]

        def online_sale_prevented(line):
            try:
                return line._is_sellable() and line._check_validity() is not None
            except UserError:
                return True

        return self.order_line.filtered(online_sale_prevented)

    def _is_commitment_date_valid(self):
        """Whether the commitment date is still up to date with the carrier constraints."""
        self.ensure_one()
        allowed_commitment_dates = (
            self.commitment_date
            and self.carrier_id
            and self.carrier_id._get_delivery_estimate_dates(order=self)
        ) or []
        if (
            not allowed_commitment_dates  # No allowed date means any date is acceptable.
            or self.commitment_date.date().isoformat() in allowed_commitment_dates
        ):
            return True

        # The commitment date is normally set by :meth:`_set_delivery_method`. Since the customer
        # has already selected a delivery method, update it manually.
        self.commitment_date = allowed_commitment_dates[0]

        if len(allowed_commitment_dates) > 1:
            message = self.env._(
                "The selected delivery date was no longer available."
                " Please pick another delivery date."
            )
        else:
            message = self.env._(
                "The estimated delivery date was no longer possible."
                " We apologize for any inconvenience."
            )
        self._add_blocking_alert(message)
        return False

    def _update_cart_taxes_and_prices(self):
        """Update the taxes and prices and return True if the total amount changed.

        :rtype: bool
        """
        self.ensure_one()

        initial_amount = self.amount_total
        self._recompute_taxes()
        self._recompute_prices()
        if self.carrier_id:
            self.with_context(keep_pickup_location=True)._set_delivery_method(self.carrier_id)
        if self.currency_id.compare_amounts(self.amount_total, initial_amount):
            self._add_warning_alert(self.env._("Prices have changed. Please review your cart."))
            return True
        return False

    def _has_blocking_alerts(self):
        """Whether the cart has pending errors that should be resolved before proceeding further in
        the checkout."""
        return any(alert.get("blocking") for alert in self._get_alerts())

    def _add_blocking_alert(self, message: str, /, **kwargs):
        """Add an alert of 'danger' level blocking the navigation to the next checkout step."""
        return self._add_danger_alert(message, blocking=True, **kwargs)

    def _clear_alerts(self):
        self.order_line._clear_alerts()
        return super()._clear_alerts()

    @api.model
    def retrieve_ecommerce_dashboard(self, domain=None, period_days=7):
        """Retrieve statistics for the eCommerce dashboard for a given period(number of days).

        :param int period_days: The selected days used to filter orders and visitors.
        :return: A dictionary containing all computed dashboard statistics.
        :rtype: dict
        """
        dashboard_data = {
            "visitors": {"total": 0, "gain": None},
            "sales": {"total": 0, "gain": None},
            "orders": {"total": 0, "gain": None},
            "to_fulfill": 0,
            "to_confirm": 0,
            "to_invoice": 0,
            "cards": {
                "to_confirm": {"label": self.env._("To Confirm"), "title": self.env._("Orders to Confirm")},
                "to_fulfill": {"label": self.env._("To Fulfill"), "title": self.env._("Orders to Fulfill")},
                "to_invoice": {"label": self.env._("To Invoice"), "title": self.env._("Orders to Invoice")},
                "visitors": {"label": self.env._("Visitors")},
                "orders": {"label": self.env._("Orders")},
                "sales": {"label": self.env._("Sales")},
            },
        }

        ecommerce_orders_domain = Domain("website_id", "!=", False) & Domain("state", "=", "sale")

        visitor_period_domain = self._get_period_domain("last_connection_datetime", period_days)
        visitor_previous_period_domain = self._get_period_domain(
            "last_connection_datetime", period_days, previous=True
        )

        current_order_totals = self._get_sale_period_totals(period_days, ecommerce_orders_domain)
        previous_order_totals = self._get_sale_period_totals(
            period_days, ecommerce_orders_domain, previous=True
        )

        current_period_totals = {
            "orders": current_order_totals["orders"],
            "sales": current_order_totals["sales_amount"],
            "visitors": self.env["website.visitor"].sudo().search_count(visitor_period_domain),
        }
        previous_period_totals = {
            "orders": previous_order_totals["orders"],
            "sales": previous_order_totals["sales_amount"],
            "visitors": self
            .env["website.visitor"]
            .sudo()
            .search_count(visitor_previous_period_domain),
        }

        self._fill_dashboard_gains(dashboard_data, current_period_totals, previous_period_totals)
        dashboard_data["sales"]["total"] = format_amount(
            self.env, dashboard_data["sales"]["total"], self.env.company.currency_id,
        )

        dashboard_data.update({
            "to_fulfill": self.search_count(
                Domain("is_unfulfilled", "=", True) & ecommerce_orders_domain
            ),
            "to_confirm": self.search_count(
                Domain("state", "=", "sent") & Domain("website_id", "!=", False)
            ),
            "to_invoice": self.search_count(
                Domain("invoice_status", "=", "to invoice") & ecommerce_orders_domain
            ),
        })

        return dashboard_data

    def _allow_express_checkout(self):
        return True

    def _get_common_product_lines(self, product_id=None):
        """Get all the lines of the current order with the given product."""
        return self.order_line.filtered(lambda sol: sol.product_id.id == product_id)

    def _get_mergeable_line_qty(self, product, uom, combination):
        """Return the quantity of the cart line that adding `product` would be merged with.

        :param product.product product: The product being added.
        :param uom.uom uom: The unit of measure of the product being added.
        :param product.template.attribute.value combination: The selected combination, including
            the no_variant and custom attribute values.
        :return: The quantity of the matching line, in `uom`, or 0 if there is none.
        :rtype: float
        """
        if not self or combination.filtered("is_custom"):
            return 0.0
        no_variant_ptavs = combination.filtered(
            lambda ptav: ptav.attribute_id.create_variant == "no_variant"
        )
        return self._cart_find_product_line(
            product.id, uom.id, no_variant_attribute_value_ids=no_variant_ptavs.sorted().ids
        )[:1].product_uom_qty

    def _get_cart_and_free_qty(self, product):
        """Get cart quantity and free quantity for given product.

        Note: self.ensure_one()

        :param product: `product.product` record.
        :returns: cart quantity and available quantity in the product uom
        :rtype: tuple
        """
        self.ensure_one()
        product.ensure_one()

        return self._get_cart_qty(product.id), self._get_free_qty(product)

    def _get_cart_qty(self, product_id, exclude_line=None):
        """Return the quantity of the given product in the current cart, if any.

        :param int product_id: `product.product` id
        :param exclude_line: an order line to exclude from the computation (e.g. the line
            currently being updated).
        :return: product quantity in the product uom
        :rtype: float
        """
        if not self:
            return 0.0
        exclude_line = exclude_line or self.env["sale.order.line"]
        order_lines = self._get_common_product_lines(product_id) - exclude_line
        return sum(
            order_lines.mapped(
                lambda sol: sol.product_uom_id._compute_quantity(
                    sol.product_uom_qty, sol.product_id.uom_id
                )
            )
        )

    def _get_free_qty(self, product):
        return self.website_id._get_product_available_qty(product, sale_order=self)

    def _get_remaining_minimum_qty(self, product, exclude_line=None, uom=None):
        """Compute the remaining minimum quantity to order for a product.

        :param product: the product to check.
        :param exclude_line: an order line to exclude from the current cart quantity (e.g. the
            line currently being updated).
        :param uom: the uom in which to express the result
        :return: the remaining minimum quantity to order for the product, in the given uom
        """
        if not product.minimum_quantity:
            return 0

        remaining_qty = max(
            product.minimum_quantity - self._get_cart_qty(product.id, exclude_line=exclude_line), 0
        )
        if uom and uom != product.uom_id:
            remaining_qty = product.uom_id._compute_quantity(remaining_qty, uom, round=False)
        return float_round(remaining_qty, precision_digits=0, rounding_method="UP")

    def _all_product_available(self):
        """Whether all the products are available on the current website."""
        if not (lines := self.order_line):
            return True
        return not any(product._is_sold_out() for product in lines.product_id)

    def _get_cart_data(self, *, clear_alerts=True) -> dict:
        """Return the shared cart data used by the OWL cart components.

        Called on the cart, or on the last order on the confirmation page, possibly empty.

        The order history isn't included, as it is only needed once the quick reorder is opened:
        see `_get_order_history_data`.

        :param bool clear_alerts: Whether to clear the alerts of the order and its lines, as they
            are transient and the components render them. Not on the cart page, which renders the
            alerts of the order after preparing its cart data, then clears them.
        :return: The lines, totals, currency and quantity of the order, whether the customer has
            an order history, and the cart page options of the current website.
        :rtype: dict
        """
        website = self.env.website
        result = {
            "lines": {},
            "totals": {},
            "has_order_history": self._has_order_history(),
            "currency_id": None,
            "cart_quantity": 0,
            "is_quantity_view_active": website.is_view_active("website_sale.product_quantity"),
            "is_wishlist_view_active": website.is_view_active("website_sale.wishlist_cart_lines"),
            "is_promo_code_view_active": website.is_view_active("website_sale.promo_code"),
            "show_product_reference_price": website.show_product_reference_price,
        }

        if not self:
            return result

        result.update({
            "lines": self._get_cart_lines_data(),
            "totals": self._get_cart_totals_data(),
            "currency_id": self.currency_id.id,
            "cart_quantity": self.cart_quantity,
        })
        if clear_alerts:
            self._clear_alerts()

        return result

    def _get_order_history_domain(self) -> Domain:
        """Return the domain of the confirmed orders of the current user on the current website, from
        which the order history is built.

        :rtype: Domain
        """
        return Domain([
            ("partner_id", "=", self.env.user.partner_id.id),
            ("state", "=", "sale"),
            ("website_id", "=", self.env.website.id),
        ])

    def _has_order_history(self) -> bool:
        """Return whether the current user has confirmed orders to reorder from, without preparing
        the order history.

        The order history can still be empty, e.g. if all its products are already in the cart.

        :rtype: bool
        """
        # The public partner is shared by all visitors: it has no order history of its own
        if self.env.website.is_public_user():
            return False
        return bool(
            self.env["sale.order"]
            .sudo()
            .search_count(self._get_order_history_domain(), limit=1),
        )

    def _get_order_history_data(self) -> dict:
        """Prepare the order history of the current user, without the products of this cart.

        The valid order lines of the last 10 confirmed orders are considered and grouped by date. An
        order line is not valid if:

        - Its product is already in the cart.
        - It's a combo parent line.
        - It has an unsellable product.
        - Its sale is prevented (zero-priced or in a restricted category).
        - It has an already seen product (duplicate or identical combo).

        The dates are represented by labels like "Today", "Yesterday", or "X days ago".

        :return: The order history, in the format
                 {'is_public_user': bool,
                  'order_history': [{'label': str, 'lines': [dict, ...]}, ...]}, where each
                 line is prepared by `sale.order.line._get_order_history_line_data`.
        :rtype: dict
        """

        def is_same_combo(line1_, line2_):
            """Check if two combo lines have the same linked product combination."""
            return line1_.linked_line_ids.product_id.ids == line2_.linked_line_ids.product_id.ids

        # The public partner is shared by all visitors: it has no order history of its own
        if self.env.website.is_public_user():
            return {"is_public_user": True, "order_history": []}

        # Get the last 10 confirmed orders from the current website user.
        previous_orders_lines_sudo = (
            self
            .env["sale.order"]
            .sudo()
            .search(self._get_order_history_domain(), order="date_order desc", limit=10)
            .order_line
        )

        # Prepare the order history.
        SaleOrderLineSudo = self.env["sale.order.line"].sudo()
        cart_lines_sudo = self.order_line
        seen_lines_sudo = SaleOrderLineSudo
        lines_per_order_date = {}
        for line_sudo in previous_orders_lines_sudo:
            # Ignore lines that are combo parents, unsellable, or prevented from sale.
            product_id = line_sudo.product_id.id
            if (
                line_sudo.linked_line_id.product_type == "combo"
                or not line_sudo._is_sellable()
                or self.env.website._prevent_product_sale(line_sudo.product_id)
            ):
                continue

            # Ignore lines that are already in the cart or have already been seen.
            is_combo = line_sudo.product_type == "combo"
            if any(
                line.product_id.id == product_id
                and (not is_combo or is_same_combo(line_sudo, line))
                for line in cart_lines_sudo + seen_lines_sudo
            ):
                continue
            seen_lines_sudo |= line_sudo

            # Group lines by date.
            days_ago = (fields.Date.context_today(self) - line_sudo.order_id.date_order.date()).days
            if days_ago == 0:
                line_group_label = self.env._("Today")
            elif days_ago == 1:
                line_group_label = self.env._("Yesterday")
            else:
                line_group_label = self.env._("%s days ago", days_ago)
            lines_per_order_date.setdefault(line_group_label, [])
            lines_per_order_date[line_group_label].append(line_sudo._get_order_history_line_data())

        # Flatten the line groups to get the final order history.
        return {
            "is_public_user": self.env.website.is_public_user(),
            "order_history": [
                {"label": label, "lines": lines} for label, lines in lines_per_order_date.items()
            ],
        }

    def _get_cart_lines_data(self) -> dict:
        return {
            "cart_lines": [line._get_cart_line_data() for line in self.website_order_line],
            # The products of the cart, which the accessories and the order history leave out:
            # they're loaded again when these change, rather than on each cart update.
            "product_ids": sorted(self.website_order_line.product_id.ids),
        }

    def _get_cart_totals_data(self) -> dict:
        tax_included = self.website_id.tax_display == "tax_included"
        return {
            "has_carrier": bool(self.carrier_id),
            "has_deliverable_products": self._has_deliverable_products(),
            "amount_delivery": self.amount_delivery,
            "amount_untaxed": self.amount_untaxed,
            "tax_subtotals": (
                self.tax_totals["subtotals"]
                if self.tax_totals and self.tax_totals["subtotals"]
                else False
            ),
            "amount_total": self.amount_total,
            "tax_included": tax_included,
            "is_paid": self._is_paid(),
            "amount_paid": self.amount_paid,
            # Which amounts of the order to show, overridable by other modules.
            "show_untaxed_amount": not tax_included,
            "show_tax_lines": True,
            "show_total": True,
        }

    def _get_cart_accessories_data(self) -> list[dict]:
        return [
            {
                "id": accessory.id,
                "product_tmpl_id": accessory.product_tmpl_id.id,
                "type": accessory.type,
                "display_name": accessory.with_context(display_default_code=False).display_name,
                "website_url": accessory.website_url,
                "website_published": accessory.website_published,
                # Unpublished products can't be accessed through `/web/image` by the customer.
                "image_uri": (
                    image_data_uri(accessory.image_128)
                    if not accessory.website_published and accessory.image_128
                    else False
                ),
                # Its `unique` URL, which the browser caches
                "image_url": self.website_id.image_url(accessory, "image_128"),
                "description_sale": accessory.description_sale,
                "combination_info": accessory._get_combination_info_variant(),
            }
            for accessory in self._cart_accessories()
        ]
