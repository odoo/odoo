# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round


class ProductRibbon(models.Model):
    _name = "product.ribbon"
    _description = "Product ribbon"
    _order = "sequence ASC, id"

    name = fields.Char(string="Ribbon Name", required=True, translate=True, size=20)
    sequence = fields.Integer(default=10)
    bg_color = fields.Char(string="Background Color", required=True, default="#000000")
    text_color = fields.Char(string="Text Color", required=True, default="#FFFFFF")
    position = fields.Selection(
        string="Position",
        selection=[("left", "Left"), ("right", "Right")],
        required=True,
        default="left",
    )
    style = fields.Selection(
        string="Style",
        selection=[("ribbon", "Ribbon"), ("tag", "Badge")],
        required=True,
        default="ribbon",
        help=(
            "Defines the display style:\n"
            "- Ribbon: Shows a ribbon banner on the product image.\n"
            "- Badge: Shows a small badge label on the product image."
        ),
    )
    assign = fields.Selection(
        string="Assign",
        selection=[
            ("manual", "Manually"),
            ("sale", "On Sale"),
            ("new", "When New"),
            ("out_of_stock", "When out of stock"),
        ],
        required=True,
        default="manual",
        help=(
            "Defines how this ribbon is assigned to products:\n"
            "- Manually: You assign the ribbon manually to products.\n"
            "- Sale: Applied when the product is visibly on sale.\n"
            "- New: Applied based on the New period you will define.\n"
            "- Out Of Stock: Applied when the product is out of stock."
        ),
    )
    new_period = fields.Integer(default=30)

    @api.constrains("assign")
    def _check_assign(self):
        """
        Ensure only one ribbon exists per automatic assign type.
        This prevents duplicates, since automatic assignment logic always uses the first ribbon
        with a given assign value.
        """
        for ribbon in self:
            if ribbon.assign != "manual":
                existing_ribbons = self.search(
                    [("id", "!=", ribbon.id), ("assign", "=", ribbon.assign)], limit=1
                )
                if existing_ribbons:
                    raise ValidationError(
                        ribbon.env._(
                            "Only one ribbon with the assign %s is allowed.",
                            dict(self._fields["assign"]._description_selection(self.env)).get(ribbon.assign),
                        )
                    )

    def _get_css_classes(self):
        """
        Return the CSS classes for this ribbon based on style and position.

        rtype: str
        """
        css_classes = ""
        match self.style:
            case "ribbon":
                css_classes += "o_wsale_ribbon"
            case "tag":
                css_classes += "o_wsale_badge"

        match self.position:
            case "left":
                css_classes += " o_left"
            case "right":
                css_classes += " o_right"
        return css_classes

    def _get_discount_percent(self, price_data):
        """Compute the discount percentage from the given price information.

        :param dict price_data: price information for the given product
        :return: the discount percentage
        :rtype: float
        """
        if not price_data or price_data.get("hide_price"):
            return 0
        if "base_price" in price_data:  # from _get_sales_prices
            before, after = price_data["base_price"], price_data.get("price_reduce") or 0
        else:  # from _get_combination_info
            before = (
                price_data.get("list_price")
                if price_data.get("has_discounted_price")
                else price_data.get("compare_list_price")
            )
            after = price_data.get("price") or 0
        if not before or before <= after:
            return 0
        return (before - after) / before * 100

    def _get_display_name(self):
        """Return the text to display for this ribbon.

        :rtype: str
        """
        if self.assign == "sale":
            discount_percent = float_round(
                self.env.context.get("ribbon_discount_percent") or 0,
                precision_rounding=1,
                rounding_method="DOWN",
            )
            if discount_percent:
                return f"-{discount_percent:g}%"
        return self.name or ""

    def _is_price_hidden(self, product, price_data):
        """Return whether the price of the given product is hidden on the website."""
        if "hide_price" in price_data:
            return price_data["hide_price"]
        website = self.env.website
        return bool(website) and website._hide_product_price(product, price_data["price_reduce"])

    def _is_applicable_for(self, product, price_data):
        """Return whether the product matches the criteria of the ribbon automatic assignment.

        :param product.product|product.template product: the displayed product, or its
            template if no variant is displayed (it is then sold out if all its variants are)
        :param dict price_data: price information for the given product
            (sales price for shop page, combination information for product page)

        :return: Whether the ribbon matches the given product and price.
        :rtype: bool
        """
        self.ensure_one()

        # Check if a discount is applied to the product using a pricelist, comparison price, or
        # others.
        if (  # noqa: SIM103
            self.assign == "sale"
            and price_data
            and (
                # for /shop page
                (
                    "base_price" in price_data
                    and (price_data["base_price"] > price_data["price_reduce"])
                )
                # for /product page
                or (
                    "compare_list_price" in price_data
                    and price_data["compare_list_price"] > price_data["price"]
                )
                or price_data.get("has_discounted_price")
            )
            # Avoid displaying the discount ribbon on hidden prices
            and not self._is_price_hidden(product, price_data)
        ):
            return True
        # Check if the product is published within the ribbon's new period.
        if (  # noqa: SIM103
            self.assign == "new"
            and (pub_date := product.publish_date)
            and self.new_period >= (fields.Datetime.today() - pub_date).days
        ):
            return True
        # Check if the product is out of stock
        if (  # noqa: SIM103
            product
            and self.assign == "out_of_stock"
            and product._is_sold_out()
        ):
            return True
        return False
