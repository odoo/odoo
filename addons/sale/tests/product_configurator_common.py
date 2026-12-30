# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase

from odoo.addons.uom.tests.common import UomCommon


class TestProductConfiguratorCommon(UomCommon, HttpCase):
    _test_user_groups = ('product.group_product_manager',)

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Setup attributes and attributes values
        cls.product_attribute_1, product_attribute_2 = cls.env["product.attribute"].create([
            {
                "name": "Legs",
                "sequence": 10,
                "value_ids": [
                    Command.create({"name": "Steel", "sequence": 1}),
                    Command.create({"name": "Aluminium", "sequence": 2}),
                    Command.create({"name": "Custom", "sequence": 3, "is_custom": True}),
                ],
            },
            {
                "name": "Color",
                "display_type": "color",
                "sequence": 20,
                "value_ids": [
                    Command.create({"name": "White", "html_color": "#FFFFFF", "sequence": 1}),
                    Command.create({"name": "Black", "html_color": "#000000", "sequence": 2}),
                ],
            },
        ])
        steel, aluminium, custom = cls.product_attribute_1.value_ids
        white, black = product_attribute_2.value_ids

        # Create the product templates
        (
            cls.product_product_custo_desk,
            cls.product_product_conf_chair,
            cls.product_product_conf_chair_floor_protect,
        ) = cls.env["product.template"].create([
            {
                "name": "Customizable Desk (TEST)",
                "standard_price": 500.0,
                "list_price": 750.0,
                "attribute_line_ids": [
                    Command.create({
                        "attribute_id": cls.product_attribute_1.id,
                        "value_ids": [Command.set((steel + aluminium + custom).ids)],
                    }),
                    Command.create({
                        "attribute_id": product_attribute_2.id,
                        "value_ids": [Command.set((white + black).ids)],
                    }),
                ],
            },
            {
                "name": "Conference Chair (TEST)",
                "image_1920": cls.file_read("product/static/img/product_product_11-image.jpg"),
                "list_price": 16.50,
                "attribute_line_ids": [
                    Command.create({
                        "attribute_id": cls.product_attribute_1.id,
                        "value_ids": [Command.set((steel + aluminium).ids)],
                    }),
                ],
            },
            {
                "name": "Chair floor protection (TEST)",
                "list_price": 12.0,
            },
        ])
        # Set up the optional products
        cls.product_product_custo_desk.optional_product_ids = cls.product_product_conf_chair
        cls.product_product_conf_chair.optional_product_ids = (
            cls.product_product_conf_chair_floor_protect
        )

        # Apply a price_extra for the attribute Aluminium
        desk_ptavs = cls.product_product_custo_desk.attribute_line_ids.product_template_value_ids
        chair_ptavs = cls.product_product_conf_chair.attribute_line_ids.product_template_value_ids
        desk_ptavs.filtered(lambda ptav: ptav.product_attribute_value_id == aluminium).price_extra = 50.40
        chair_ptavs.filtered(lambda ptav: ptav.product_attribute_value_id == aluminium).price_extra = 6.40

        # Disable the aluminium + black product
        cls.product_product_custo_desk._get_variant_for_combination(
            desk_ptavs.filtered(lambda ptav: ptav.product_attribute_value_id in aluminium + black)
        ).active = False
