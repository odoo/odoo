# Part of Odoo. See LICENSE file for full copyright and licensing details.


from odoo import Command
from odoo.tests import tagged

from odoo.addons.website_sale_collect.tests.common import ClickAndCollectCommon


@tagged("post_install", "-at_install")
class TestProductTemplate(ClickAndCollectCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    def test_out_of_stock_product_available_when_allow_continue_selling(self):
        product = self._create_product(allow_out_of_stock_order=True)
        self.free_delivery.is_published = True
        with self.mock_request(sale_order_id=self.cart.id) as request:
            comb_info = self.env["product.template"].with_context(
                website_sale_product_page=True
            )._get_additional_combination_info(
                product,
                quantity=1,
                uom=self.uom_unit,
                website=self.website,
                pricelist=request.pricelist,
                fiscal_position=request.fiscal_position,
            )
        self.assertTrue(comb_info["delivery_data"]["stock_data"]["in_stock"])
        self.assertTrue(comb_info["in_store_data"]["stock_data"]["in_stock"])

    def test_click_and_collect_unavailable_for_product_with_excluded_tag(self):
        """Pick Up in Store hidden when product has a tag excluded by the delivery method."""
        excluded_tag = self.env["product.tag"].create({"name": "Multiple Products"})
        self.in_store_dm.excluded_tag_ids = [Command.set(excluded_tag.ids)]
        self.storable_product.all_product_tag_ids = [Command.set(excluded_tag.ids)]
        with self.mock_request(sale_order_id=self.cart.id) as request:
            combination_info = self.env["product.template"].with_context(
                website_sale_product_page=True
            )._get_additional_combination_info(
                self.storable_product,
                quantity=3,
                uom=self.uom_unit,
                website=self.website,
                pricelist=request.pricelist,
                fiscal_position=request.fiscal_position,
            )
        self.assertFalse(combination_info.get("in_store_data"))
