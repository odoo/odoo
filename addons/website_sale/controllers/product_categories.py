# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import Controller, route


class WebsiteSaleProductCategoriesController(Controller):
    @route(
        "/website_sale/snippet/product_categories",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
        website=True,
        replica=True,
    )
    def get_categories_with_children(self, category_ids, with_top_categories=False):
        """Return the given categories with their children, the top-level categories if requested,
        and whether the user can rename the categories.
        """
        if not self.env.website.has_ecommerce_access():
            return {"categories": {}, "top_category_ids": [], "can_rename_categories": False}

        Category = self.env["product.public.category"]
        top_category_ids = (
            Category._get_product_categories_snippet_top_categories().ids
            if with_top_categories
            else []
        )
        return {
            "categories": Category._prepare_product_categories_snippet_data([
                int(category_id) for category_id in category_ids
            ]),
            "top_category_ids": top_category_ids,
            "can_rename_categories": Category.has_access("write"),
        }
