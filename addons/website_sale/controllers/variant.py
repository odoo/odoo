# Part of Odoo. See LICENSE file for full copyright and licensing details

from odoo.http import Controller, request, route


class WebsiteSaleVariantController(Controller):
    @route(
        "/website_sale/get_combination_info",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
        website=True,
        replica=True,
    )
    def get_combination_info_website(
        self, product_template_id, product_id, combination, add_qty, uom_id=None, **_kwargs
    ):
        """Return website-specific info about a variant, in addition to the info returned by
        `_get_combination_info`, based on a given combination.

        :param int product_template_id: The product.template with variants.
        :param int product_id: The currently selected product.product variant, or 0 if none
            selected.
        :param list[int] combination: The chosen option for each attribute, as
            `product.template.attribute.value` ids.
        :param float add_qty: The quantity intended to be added, for display purposes (e.g. 1).
        """
        request.update_context(website_sale_product_page=True)
        product_template_id = product_template_id and int(product_template_id)
        product_id = product_id and int(product_id)
        add_qty = (add_qty and float(add_qty)) or 1.0

        product_template = self.env["product.template"].browse(product_template_id)

        combination_ptavs = self.env["product.template.attribute.value"].browse(combination)
        combination_info = product_template._get_combination_info(
            combination=combination_ptavs, product_id=product_id, add_qty=add_qty, uom_id=uom_id
        )
        combination_info["currency_precision"] = combination_info["currency"].decimal_places

        for key in (
            # Only provided to ease server-side computations.
            "product_taxes",
            "taxes",
            "currency",
            "combination",
            # Only used in Google Merchant Center logic, not client-side.
            "discount_start_date",
            "discount_end_date",
        ):
            combination_info.pop(key)

        product = self.env["product.product"].browse(combination_info["product_id"])
        is_same_variant = product and product.id == product_id

        specifications_template = None

        if self.env.website.is_view_active("website_sale.accordion_specs_item"):
            specifications_template = "website_sale.product_accordion"
        elif self.env.website.is_view_active(
            "website_sale.product_specifications_bottom"
        ) or self.env.website.is_view_active("website_sale.product_specifications_top"):
            specifications_template = "website_sale.product_spec_section"

        if specifications_template and (
            not is_same_variant
            or combination_ptavs - product.product_template_attribute_value_ids
            or any(
                attribute_line.attribute_id.display_type == "multi"
                for attribute_line in product_template.valid_product_template_attribute_line_ids
            )
        ):
            combination_info["product_specifications"] = self.env["ir.ui.view"]._render_template(
                specifications_template,
                values={
                    "combination": combination_ptavs,
                    "product": product_template,
                    "product_variant": product,
                    "website": self.env.website,
                },
            )

        if is_same_variant:
            combination_info["no_product_change"] = True
            return combination_info

        if self.env.website.product_page_image_width != "none" and not self.env.context.get(
            "website_sale_no_images", False
        ):
            product_or_template = product or product_template
            combination_info["display_image"] = bool(product_or_template.image_128)
            combination_info["carousel"] = self.env.website._render_template(
                "website_sale.shop_product_images",
                values={
                    "product": product_template,
                    "product_variant": product,
                    "website": self.env.website,
                },
            )

        if self.env.website.is_view_active("website_sale.documents"):
            combination_info["documents"] = self.env.website._render_template(
                "website_sale.documents",
                values={"product": product_template, "product_variant": product},
            )

        if self.env.website.is_view_active("website_sale.product_tags"):
            all_tags = product.all_product_tag_ids if product else product_template.product_tag_ids
            combination_info["product_tags"] = self.env.website._render_template(
                "website_sale.product_tags",
                values={"all_product_tags": all_tags.filtered("visible_to_customers")},
            )

        combination_info["packaging_selector"] = self.env["ir.ui.view"]._render_template(
            "website_sale.product_packaging_selector",
            values={
                "product": product_template,
                "product_variant": product,
                "combination_info": combination_info,
            },
        )

        return combination_info

    @route(
        "/website_sale/get_attribute_images",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
        website=True,
        replica=True,
    )
    def get_dynamic_attribute_images(self, product_template_id, combination, **_kwargs):
        """Return the 'closest variant' image for every value based on the current selection.
        Used if the `is_thumbnail_visible` option is active on the attribute.

        :param int product_template_id: the `product.template` being displayed.
        :param list combination: the `product.template.attribute.value` ids selected on the
            product template
        :return: A dictionary mapping attribute value IDs to their corresponding image URLs.
        """
        product_template = self.env["product.template"].browse(int(product_template_id))
        return product_template._get_dynamic_attribute_images(
            self.env["product.template.attribute.value"].browse(combination).exists().ids,
            self.env.website.id,
        )

    @route("/sale/create_product_variant", type="jsonrpc", auth="public", methods=["POST"])
    def create_product_variant(
        self, product_template_id, product_template_attribute_value_ids, **_kwargs
    ):
        """Old product configurator logic, only used by frontend configurator, will be
        deprecated soon."""
        return (
            self
            .env["product.template"]
            .browse(int(product_template_id))
            .create_product_variant(product_template_attribute_value_ids)
        )
