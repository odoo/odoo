# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route

from odoo.addons.sale.controllers.product_configurator import SaleProductConfiguratorController
from odoo.addons.website_sale.controllers.main import WebsiteSale


class WebsiteSaleProductConfiguratorController(SaleProductConfiguratorController, WebsiteSale):
    @route(
        route="/website_sale/product_configurator/get_values",
        type="jsonrpc",
        auth="public",
        website=True,
        readonly=True,
    )
    def website_sale_product_configurator_get_values(self, *args, **kwargs):
        product_template_id = kwargs.get("product_template_id")
        product_template = self._get_product_template(product_template_id)
        if product_template._is_donation():
            return {}
        self._populate_currency_and_pricelist(kwargs)
        return super().sale_product_configurator_get_values(*args, **kwargs)

    def should_show_product_configurator(
        self, single_product_variant_dict, product_template, is_product_configured=False, **kwargs
    ):
        """Return whether the product configurator dialog should be shown.

        :param dict single_product_variant_dict: Information about the single product variant.
        :param product.template product_template: The product.template record being checked.
        :param bool is_product_configured: Whether the product is already configured.
        :rtype: bool
        :return: Whether the product configurator dialog should be shown.
        """
        if not request.is_frontend:
            return super().should_show_product_configurator(
                single_product_variant_dict,
                product_template,
                is_product_configured=is_product_configured,
                **kwargs,
            )
        has_optional_products = bool(
            product_template.optional_product_ids.filtered(self._should_show_product)
        )
        return (
            has_optional_products
            or not (single_product_variant_dict.get("product_id") or is_product_configured)
            or (len(product_template._get_available_uoms()) > 1 and not is_product_configured)
        )

    def _get_product_template(self, product_template_id):
        if request.is_frontend:
            combo_item = (
                self
                .env["product.combo.item"]
                .sudo()
                .search([("product_id.product_tmpl_id.id", "=", product_template_id)])
            )
            if combo_item and self.env["product.template"].sudo().search_count([
                ("combo_ids", "in", combo_item.mapped("combo_id.id")),
                ("website_published", "=", True),
            ]):
                return self.env["product.template"].sudo().browse(product_template_id)
        return super()._get_product_template(product_template_id)

    def _get_product_information(
        self, product_template, combination, *args, quantity=1, product_uom_id=False, **kwargs
    ):
        """Override of `sale` to initialize the quantity to the remaining minimum quantity."""
        if (
            request.is_frontend
            and product_template.minimum_quantity
            and (product := product_template._get_variant_for_combination(combination))
        ):
            uom = self.env["uom.uom"].browse(product_uom_id) or product._get_main_uom()
            quantity = max(quantity, request.cart._get_remaining_minimum_qty(product, uom=uom))
        return super()._get_product_information(
            product_template,
            combination,
            *args,
            quantity=quantity,
            product_uom_id=product_uom_id,
            **kwargs,
        )

    @route(
        route="/website_sale/product_configurator/create_product",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
        website=True,
    )
    def website_sale_product_configurator_create_product(self, *args, **kwargs):
        return super().sale_product_configurator_create_product(*args, **kwargs)

    @route(
        route="/website_sale/product_configurator/update_combination",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
        website=True,
        readonly=True,
    )
    def website_sale_product_configurator_update_combination(self, *args, **kwargs):
        self._populate_currency_and_pricelist(kwargs)
        return super().sale_product_configurator_update_combination(*args, **kwargs)

    @route(
        route="/website_sale/product_configurator/get_optional_products",
        type="jsonrpc",
        auth="public",
        website=True,
        readonly=True,
    )
    def website_sale_product_configurator_get_optional_products(self, *args, **kwargs):
        self._populate_currency_and_pricelist(kwargs)
        return super().sale_product_configurator_get_optional_products(*args, **kwargs)

    def _get_basic_product_information(
        self,
        product_or_template,
        pricelist,
        combination,
        currency=None,
        date=None,
        uom=None,
        **kwargs,
    ):
        """Override of `sale` to append website data and apply taxes.

        :param product.product|product.template product_or_template: The product for which to seek
            information.
        :param product.pricelist pricelist: The pricelist to use.
        :param product.template.attribute.value combination: The combination of the product.
        :param res.currency|None currency: The currency of the transaction.
        :param datetime|None date: The date of the `sale.order`, to compute the price at the right
            rate.
        :param dict kwargs: Locally unused data passed to `super`.
        :rtype: dict
        :return: A dict with the following structure:
            {
                ...  # fields from `super`.
                'price': float,
                'can_be_sold': bool,
                'category_name': str,
                'currency_name': str,
                'strikethrough_price': float,  # if there's a strikethrough_price to display.
            }
        """
        basic_product_information = super()._get_basic_product_information(
            product_or_template.with_context(display_default_code=not request.is_frontend),
            pricelist,
            combination,
            currency=currency,
            date=date,
            uom=uom,
            **kwargs,
        )

        if request.is_frontend:
            has_zero_price = currency.is_zero(basic_product_information["price"])
            basic_product_information["can_be_sold"] = not self.env.website._prevent_product_sale(
                product_or_template, has_zero_price
            )
            # Don't compute the strikethrough price if there's a custom price (i.e. if `price_info`
            # is populated).
            strikethrough_price = (
                self._get_strikethrough_price(
                    product_or_template.with_context(
                        uom=uom, **product_or_template._get_product_price_context(combination)
                    ),
                    currency,
                    date,
                    basic_product_information["price"],
                    basic_product_information["pricelist_rule_id"],
                )
                if "price_info" not in basic_product_information
                else None
            )
            if strikethrough_price:
                basic_product_information["strikethrough_price"] = strikethrough_price
            if self.env.website.show_product_reference_price:
                product_uom_price = (uom or product_or_template._get_main_uom())._compute_price(
                    basic_product_information["price"], product_or_template.uom_id
                )
                basic_product_information.update({
                    "base_unit_name": product_or_template.base_unit_name,
                    "base_unit_price": product_or_template._get_base_unit_price(product_uom_price),
                })
            if product_or_template.is_product_variant and product_or_template.minimum_quantity:
                basic_product_information["minimum_qty"] = request.cart._get_remaining_minimum_qty(
                    product_or_template, uom=uom
                )
        return basic_product_information

    def _get_ptav_price_extra(self, ptav, currency, date, product_or_template):
        """Override of `sale` to apply taxes.

        :param product.template.attribute.value ptav: The product template attribute value for which
            to compute the extra price.
        :param res.currency currency: The currency to compute the extra price in.
        :param datetime date: The date to compute the extra price at.
        :param product.product|product.template product_or_template: The product on which the
            product template attribute value applies.
        :rtype: float
        :return: The extra price for the product template attribute value.
        """
        price_extra = super()._get_ptav_price_extra(ptav, currency, date, product_or_template)
        website = request.env.website
        if website:
            return product_or_template._apply_taxes_to_price(price_extra, currency, website=website)
        return price_extra

    def _get_strikethrough_price(
        self, product_or_template, currency, date, price, pricelist_rule_id=None
    ):
        """Return the strikethrough price of the product, if there is one.

        :param product.product|product.template product_or_template: The product for which to
            compute the strikethrough price.
        :param res.currency currency: The currency to compute the strikethrough price in.
        :param datetime date: The date to compute the strikethrough price at.
        :param float price: The actual price of the product.
        :rtype: float|None
        :return: The strikethrough price of the product, if there is one.
        """
        uom = product_or_template.env.context.get("uom")
        pricelist_rule = self.env["product.pricelist.item"].browse(pricelist_rule_id)

        # First, try to use the base price as the strikethrough price.
        # Apply taxes before comparing it to the actual price.
        if pricelist_rule._show_discount_on_shop():
            pricelist_base_price = product_or_template._apply_taxes_to_price(
                pricelist_rule._compute_price_before_discount(
                    product=product_or_template,
                    quantity=1.0,
                    uom=uom or product_or_template._get_main_uom(),
                    date=date,
                    currency=currency,
                ),
                currency,
                website=self.env.website,
            )
            # Only show the base price if it's greater than the actual price.
            if currency.compare_amounts(pricelist_base_price, price) == 1:
                return pricelist_base_price

        # Second, try to use `compare_list_price` as the strikethrough price.
        # Don't apply taxes since this price should always be displayed as is.
        if (
            self.env["res.groups"]._is_feature_enabled(
                "website_sale.group_product_price_comparison"
            )
            and product_or_template.compare_list_price
        ):
            compare_list_price = product_or_template.currency_id._convert(
                from_amount=product_or_template.compare_list_price,
                to_currency=currency,
                company=self.env.company,
                date=date,
                round=False,
            )
            if uom and uom != product_or_template.uom_id:
                compare_list_price = product_or_template.uom_id._compute_price(
                    compare_list_price, uom
                )
            # Only show `compare_list_price` if it's greater than the actual price.
            if currency.compare_amounts(compare_list_price, price) == 1:
                return compare_list_price
        return None

    def _should_show_product(self, product_template):
        """Override of `sale` to only show products that can be added to the cart.

        :param product.template product_template: The product being checked.
        :rtype: bool
        :return: Whether the product should be shown in the configurator.
        """
        should_show_product = super()._should_show_product(product_template)
        if request.is_frontend:
            return (
                should_show_product
                and product_template._has_ecommerce_sellable_variants()
                and product_template.filtered_domain(self.env.website.website_domain())
            )
        return should_show_product
