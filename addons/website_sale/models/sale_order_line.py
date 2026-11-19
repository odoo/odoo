# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero
from odoo.tools.image import image_data_uri


class SaleOrderLine(models.Model):
    _name = "sale.order.line"
    _inherit = [
        "sale.order.line",
        # Add global alert to the order lines, rendered on the checkout page.
        # Note: alerts are transient, they are cleared after being rendered.
        "website.checkout.alert.mixin",
    ]

    name_short = fields.Char(compute="_compute_name_short")
    is_donation = fields.Boolean(compute="_compute_is_donation")

    # === COMPUTE METHODS ===#

    @api.depends("name", "product_id.display_name")
    def _compute_name_short(self):
        """Compute a short name for this sale order line, to be used on the website where we don't
        have much space. To keep it short, instead of using the first line of the description,
        we take the product name without the internal reference.
        """
        for record in self:
            if record.product_id:
                record.name_short = record.product_id.with_context(
                    display_default_code=False
                ).display_name
            else:
                record.name_short = record.name.splitlines()[0]

    # === BUSINESS METHODS ===#

    def get_description_following_lines(self):
        return self.name.splitlines()

    def _get_combination_name(self):
        return self.product_id.product_template_attribute_value_ids._get_combination_name()

    def _get_line_header(self):
        if not self.product_template_attribute_value_ids:
            return self.name_short
        # not display_name because we don't want the combination name or the code.
        return self.product_id.name

    def _get_order_date(self):
        self.ensure_one()
        if self.order_id.website_id and self.state == "draft":
            # cart prices must always be computed based on the current time, not on the order
            # creation date.
            return fields.Datetime.now()
        return super()._get_order_date()

    def _get_displayed_unit_price(self):
        # The displayed "unit" price is the price for a single unit of the product, before applying
        # any discounts. The displayed "cart" price is the price for the SOL's quantity of the
        # product, after applying any discounts. Both prices rely on the same computation, but we
        # need to force the discount to 0, and the quantity to 1 in order to compute the "unit"
        # price from the "cart" price.
        return self._get_cart_display_price(discount=0.0, quantity=1.0)

    def _get_selected_combo_items(self):
        if self.product_id.type == "combo":
            return [
                {
                    "id": linked_line.combo_item_id.id,
                    "quantity": linked_line.selected_combo_item_qty,
                    "no_variant_ptav_ids": linked_line.product_no_variant_attribute_value_ids.ids,
                    "custom_ptavs": [
                        {
                            "id": pcav.custom_product_template_attribute_value_id.id,
                            "value": pcav.custom_value,
                        }
                        for pcav in linked_line.product_custom_attribute_value_ids
                    ],
                }
                for linked_line in self.linked_line_ids
            ]

        return None

    def _get_displayed_quantity(self):
        rounded_uom_qty = round(
            self.product_uom_qty, self.env["decimal.precision"].precision_get("Product Unit")
        )
        return (int(rounded_uom_qty) == rounded_uom_qty and int(rounded_uom_qty)) or rounded_uom_qty

    def _is_reorder_allowed(self):
        self.ensure_one()
        return (
            bool(self.product_id)
            and self.product_id._is_add_to_cart_allowed()
            and self._is_product_line()
            and not self.combo_item_id
            and not self._is_custom_cart_line()
        )

    def _get_cart_display_price(self, **kwargs):
        """Return the price to display in the cart for this line, depending on the tax display mode.

        :param kwargs: Additional parameters to pass to the tax computation methods. They should
            match the kwargs of `account.tax._prepare_base_line_for_taxes_computation()`.
        :return: The price to display in the cart for this line.
        """
        self.ensure_one()

        AccountTax = self.env["account.tax"]
        lines_with_price = self._get_lines_with_price()
        base_lines = [
            line._prepare_base_line_for_taxes_computation(**kwargs) for line in lines_with_price
        ]
        AccountTax._add_tax_details_in_base_lines(base_lines, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, self.company_id)
        tax_totals = AccountTax._get_tax_totals_summary(
            base_lines=base_lines,
            currency=self.currency_id or self.company_id.currency_id,
            company=self.company_id,
        )
        return (
            tax_totals["base_amount_currency"]
            if self.order_id.website_id.tax_display == "tax_excluded"
            else tax_totals["total_amount_currency"]
        )

    def _check_validity(self):
        website = self.order_id.website_id
        if self.product_type == "combo":
            # Sudo and search instead of using `linked_line_ids`: this method may run as a
            # non-privileged (e.g. public) user, and on a line that was just re-browsed after its
            # combo item lines were created in the same transaction (e.g. `cart.py`'s
            # `add_to_cart`), where the relational field's cache can be stale.
            combo_item_lines = (
                self
                .env["sale.order.line"]
                .sudo()
                .search([("linked_line_id", "=", self.id), ("combo_item_id", "!=", False)])
            )
            for combo in self.product_template_id.sudo().combo_ids:
                combo_item_ids = combo.combo_item_ids.ids
                selected_qty = sum(
                    combo_item_line.selected_combo_item_qty
                    for combo_item_line in combo_item_lines
                    if combo_item_line.combo_item_id.id in combo_item_ids
                )
                # `included_qty` is 0 for POS upsell combos; require 1 item in Sales instead.
                included_qty = combo.included_qty or 1
                if selected_qty != included_qty:
                    raise UserError(
                        self.env._(
                            "The number of selected items for combo '%(combo)s'"
                            " (%(selected_qty)s) must match the included quantity"
                            " (%(included_qty)s).",
                            combo=combo.name,
                            selected_qty=selected_qty,
                            included_qty=included_qty,
                        )
                    )
        if (
            not self.combo_item_id
            and website.prevent_sale
            and website._prevent_product_sale(
                self.product_template_id,
                self.currency_id.is_zero(sum(self._get_lines_with_price().mapped("price_unit"))),
            )
            # Only allow zero-price exemption for zero_price mode, not for category-based prevention
            and not (
                website.prevent_sale_for == "zero_price"
                and self.product_template_id.service_tracking
                in self.env["product.template"]._get_product_types_allow_zero_price()
            )
        ):
            raise UserError(
                self.env._(
                    "The given product does not have a price therefore it cannot be added to cart."
                )
            )

    def _should_show_strikethrough_price(self) -> bool:
        """Compute whether the strikethrough price should be shown.

        The strikethrough price should be shown if there is a discount on a sellable line for
        which a price unit is non-zero.

        :return: Whether the strikethrough price should be shown.
        """
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        return (
            bool(self.discount)
            and self._is_sellable()
            and not float_is_zero(self._get_displayed_unit_price(), precision_digits=precision)
        )

    def _is_sellable(self):
        """Check if a line is sellable or not, i.e the link is clickable in the cart or not.

        A line is sellable if the product is published and not a delivery line.

        :return: Whether the line is sellable or not.
        :rtype: bool
        """
        return (
            bool(self.product_id)
            and self.product_id._is_published()
            and not self._is_custom_cart_line()
            and not self.is_delivery
        )

    @api.depends("product_id")
    def _compute_is_donation(self):
        for line in self:
            line.is_donation = bool(line.product_id and line.product_id._is_donation())

    def _compute_price_unit(self):
        """Override of `sale` to prevent recomputing the price of donation lines.

        Donation lines have a user-selected price that must never be overwritten by pricelist rules.
        """
        donation_lines = self.filtered("is_donation")
        super(SaleOrderLine, self - donation_lines)._compute_price_unit()

    def _compute_discount(self):
        donation_lines = self.filtered("is_donation")
        donation_lines.discount = 0.0
        super(SaleOrderLine, self - donation_lines)._compute_discount()

    def _get_minimum_line_quantity(self):
        """Return the lowest quantity this line can be set to without breaking the minimum
        quantity required to purchase the product, considering the other lines of the same
        product in the cart.
        """
        self.ensure_one()
        if not self.product_id.minimum_quantity:
            return 0

        return self.order_id._get_remaining_minimum_qty(
            self.product_id, exclude_line=self, uom=self.product_uom_id
        )

    def _get_max_line_qty(self):
        max_quantity = self._get_max_available_qty()
        return self.product_uom_qty + max_quantity if (max_quantity is not None) else None

    def _get_max_available_qty(self):
        """Return the max quantity of a combo product.

        It is the max quantity of its selected combo item with the lowest max quantity. If none of
        the combo items has a max quantity, then the combo product also has no max quantity.
        """
        self.ensure_one()
        cart_and_free_quantities = [
            line.order_id._get_cart_and_free_qty(line.product_id)
            for line in self._get_lines_with_price()
            if line.product_id.is_storable and not line.product_id.allow_out_of_stock_order
        ]
        max_quantities = [free_qty - cart_qty for cart_qty, free_qty in cart_and_free_quantities]
        return min(max_quantities, default=None)

    def _get_shop_warning_stock(self, desired_quantity, available_quantity):
        self.ensure_one()
        if available_quantity <= 0.0:
            return self.env._("This product is no longer available.")
        return self.env._(
            "You requested %(desired)g %(product_name)s, but only %(available)g are available in"
            " stock.",
            desired=desired_quantity,
            product_name=self.product_id.display_name,
            available=available_quantity,
        )

    def _get_shop_warning_minimum_qty(self, remaining_min_qty):
        self.ensure_one()
        return self.env._(
            "%(product_name)s requires a minimum of %(min_qty)g; please add %(missing_qty)g more"
            " to your cart.",
            product_name=self.product_id.display_name,
            min_qty=self.product_id.minimum_quantity,
            missing_qty=remaining_min_qty,
        )

    def _check_availability(self):
        """Check there is sufficient stock to fulfill the cart quantity for the product in the
        current line.

        Note: `self.ensure_one()`.

        :return: True if the product is available, False otherwise.
        :rtype: bool
        """
        self.ensure_one()
        if self.product_id.is_storable and not self.product_id.allow_out_of_stock_order:
            cart_qty, avl_qty = self.order_id._get_cart_and_free_qty(self.product_id)
            if cart_qty > avl_qty:
                self._add_warning_alert(self._get_shop_warning_stock(cart_qty, max(avl_qty, 0)))
                return False
        return True

    def _check_minimum_qty(self):
        """Check that the line's quantity meets the minimum quantity required to purchase the
        product in the current line.

        :return: True if the quantity is valid, False otherwise.
        :rtype: bool
        """
        self.ensure_one()
        remaining_min_qty = self.order_id._get_remaining_minimum_qty(self.product_id)
        if remaining_min_qty > 0:
            self._add_warning_alert(self._get_shop_warning_minimum_qty(remaining_min_qty))
            return False
        return True

    def _show_line_in_cart(self):
        self.ensure_one()
        return self._is_product_line() and not self.combo_item_id

    def _is_invalid_line(self):
        """Whether the line must be removed when verifying the cart content.

        Only lines holding a product bought through the shop are dropped, once that product can
        no longer be bought. Combo choices and the lines of custom flows (donations, event
        tickets, appointments, rewards, ...) rely on products deliberately not sold on the shop.

        :rtype: bool
        """
        self.ensure_one()
        if (
            not self.product_id
            or not self._is_product_line()
            or self.combo_item_id  # Checks are handled through the combo product line
            or self._is_custom_cart_line()
        ):
            return False
        return not self.product_id._is_add_to_cart_allowed()

    def _is_custom_cart_line(self):
        """Allow defining special lines that shouldn't be updated by standard checkout flows."""
        if self.linked_line_id:
            return self.linked_line_id._is_custom_cart_line()
        return False

    def _get_cart_line_data(self) -> dict:
        product_sudo = self.product_id
        cart_display_price = self._get_cart_display_price()

        line_data = {
            "id": self.id,
            "name_short": self.name_short,
            "header_name": self._get_line_header(),
            "displayed_quantity": self._get_displayed_quantity(),
            "displayed_unit_price": self._get_displayed_unit_price(),
            "product_price": cart_display_price,
            "base_unit_price": product_sudo.base_unit_price,
            "product_uom_qty": self.product_uom_qty,
            "max_quantity": self._get_max_line_qty(),
            "min_quantity": self._get_minimum_line_quantity(),
            "is_sellable": (is_sellable := self._is_sellable()),
            "combination_name": self._get_combination_name(),
            "should_show_strikethrough_price": self._should_show_strikethrough_price(),
            "description_lines": list(self.get_description_following_lines()),
            "alert_message": self._join_alert_messages(),
            "alert_level": self._get_max_alert_level(),
            # Additional details shown under the product name in the cart summary, e.g. the
            # event slot. Other modules can append to this list.
            "short_summary": [],
        }

        if not product_sudo:  # e.g. a line added from the backend with a description only
            line_data["image_url"] = "/web/static/img/placeholder.png"
            return line_data

        line_data.update({
            "product_id": product_sudo.id,
            "website_url": product_sudo.website_url,
            # Its `unique` URL, which the browser caches
            "image_url": self.order_id.website_id.image_url(product_sudo, "image_128"),
            "product_base_unit_price": product_sudo._get_base_unit_price(
                cart_display_price / self.product_uom_qty
            )
            if self.product_uom_qty
            else 0.0,
            "base_unit_name": product_sudo.base_unit_name,
        })

        if not is_sellable and product_sudo.image_128:
            # Unsellable products can't be accessed through `/web/image` by the customer.
            line_data["image_uri"] = image_data_uri(product_sudo.image_128)

        if self.product_id._has_multiple_uoms():
            line_data["uom_name"] = self.product_uom_id.name

        if self.product_type == "combo":
            line_data["is_combo"] = True
            line_data["combo_item_lines"] = [
                combo_item_line._get_combo_item_line_data()
                for combo_item_line in self.linked_line_ids.filtered("combo_item_id")
            ]

        return line_data

    def _get_combo_item_line_data(self) -> dict:
        line_data = {
            "id": self.id,
            "displayed_quantity": self._get_displayed_quantity(),
            "name_short": self.name_short,
            "description_lines": list(self.get_description_following_lines()),
        }
        # Only the sellable items link to their product page.
        if self._is_sellable():
            line_data["website_url"] = self.product_id.website_url

        return line_data

    def _get_order_history_line_data(self) -> dict:
        history_line = {
            "id": self.id,
            "name_short": self.name_short,
            "product_id": self.product_id.id,
            "product_tmpl_id": self.product_id.product_tmpl_id.id,
            # Its `unique` URL, which the browser caches
            "image_url": self.order_id.website_id.image_url(self.product_id, "image_128"),
            "combination_info_variant": self.product_id._get_combination_info_variant(),
            "product_uom_qty": self.product_uom_qty,
        }
        if self.product_id._has_multiple_uoms():
            history_line["uom_name"] = self.product_uom_id.name

        if self.product_type == "combo":
            history_line["is_combo"] = True
            history_line["combo_item_lines"] = [
                combo_item_line._get_combo_item_line_data()
                for combo_item_line in self.linked_line_ids.filtered("combo_item_id")
            ]
            history_line["selected_combo_items"] = self._get_selected_combo_items()

        return history_line
