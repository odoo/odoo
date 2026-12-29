# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.base.tests.common import HttpCaseWithUserDemo, HttpCaseWithUserPortal
from odoo.addons.sale.tests.product_configurator_common import TestProductConfiguratorCommon
from odoo.addons.website.tests.common import HttpCaseWithWebsiteUser


@tagged("post_install", "-at_install")
class TestCustomize(
    HttpCaseWithUserDemo,
    HttpCaseWithUserPortal,
    TestProductConfiguratorCommon,
    HttpCaseWithWebsiteUser,
):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",  # product.attribute / product.template setup
    )

    _test_user_name = "Test User"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref("base.us")

        product_attribute = cls.env["product.attribute"].create({
            "name": "Legs",
            "visibility": "visible",
            "sequence": 10,
            "value_ids": [
                Command.create({"name": "Steel - Test", "sequence": 1}),
                Command.create({"name": "Aluminium", "sequence": 2}),
            ],
        })
        # create a template
        product_template = cls.env["product.template"].create({
            "name": "Test Product",
            "is_published": True,
            "list_price": 750,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": product_attribute.id,
                    "value_ids": [Command.set(product_attribute.value_ids.ids)],
                })
            ],
        })

        tax = cls.env["account.tax"].create({"name": "Test tax", "amount": 10})
        product_template.taxes_id = tax

        # set a different price on the variants to differentiate them
        product_template_attribute_values = cls.env["product.template.attribute.value"].search([
            ("product_tmpl_id", "=", product_template.id)
        ])

        for ptav in product_template_attribute_values:
            if ptav.name == "Steel - Test":
                ptav.price_extra = 0
            else:
                ptav.price_extra = 50.4

        # Ensure that no pricelist is available during the test.
        # This ensures that tours which triggers on the amounts will run properly, and that the
        # currency will be the company currency.
        cls.env["product.pricelist"].action_archive()

    def test_01_admin_shop_custom_attribute_value_tour(self):
        self.group_user.sudo()._apply_group(self.quick_ref("product.group_product_pricelist"))
        self.env["product.pricelist"].sudo().create({
            "name": "Custom pricelist (TEST)",
            "sequence": 4,
            "item_ids": [
                (
                    0,
                    0,
                    {
                        "base": "list_price",
                        "applied_on": "1_product",
                        "product_tmpl_id": self.product_product_custo_desk.id,
                        "price_discount": 20,
                        "min_quantity": 2,
                        "compute_price": "discount",
                    },
                )
            ],
        })
        self.start_tour(
            self.product_product_custo_desk.website_url,
            "website_sale.custom_attribute_value_advanced",
            login="admin",
        )

    def test_02_admin_shop_custom_attribute_value_tour(self):
        # Make sure pricelist rule exist
        self.env["product.pricelist"].sudo().create({
            "name": "Base Pricelist",
            "item_ids": [
                Command.create({
                    "base": "list_price",
                    "applied_on": "1_product",
                    "product_tmpl_id": self.product_product_custo_desk.id,
                    "price_discount": 20,
                    "min_quantity": 2,
                    "compute_price": "discount",
                })
            ],
        })

        self.start_tour(
            self.product_product_custo_desk.website_url,
            "website_sale.custom_attribute_value",
            login="admin",
        )

    def test_03_public_tour_shop_dynamic_variants(self):
        """The goal of this test is to make sure product variants with dynamic
        attributes can be created by the public user (when being added to cart).
        """
        product_attribute = self.env["product.attribute"].create({
            "name": "Dynamic Attribute",
            "create_variant": "dynamic",
            "value_ids": [
                Command.create({"name": "Dynamic Value 1"}),
                Command.create({"name": "Dynamic Value 2"}),
            ],
        })

        # create the template
        product_template = self.env["product.template"].create({
            "name": "Dynamic Product",
            "website_published": True,
            "list_price": 10,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": product_attribute.id,
                    "value_ids": [Command.set(product_attribute.value_ids.ids)],
                })
            ],
        })

        # set a different price on the variants to differentiate them
        product_template_attribute_values = self.env["product.template.attribute.value"].search([
            ("product_tmpl_id", "=", product_template.id)
        ])

        for ptav in product_template_attribute_values:
            if ptav.name == "Dynamic Value 1":
                ptav.price_extra = 10
            else:
                # 0 to not bother with the pricelist of the public user
                ptav.price_extra = 0

        self.start_tour(product_template.website_url, "website_sale.dynamic_variants")

    def test_04_portal_tour_deleted_archived_variants(self):
        """The goal of this test is to make sure deleted and archived variants
        are shown as impossible combinations.

        Using "portal" to have various users in the tests.
        """
        # create the attribute
        product_attribute = self.env["product.attribute"].create({
            "name": "My Attribute",
            "create_variant": "always",
            "value_ids": [
                Command.create({"name": "My Value 1"}),
                Command.create({"name": "My Value 2"}),
                Command.create({"name": "My Value 3"}),
            ],
        })

        # create the template
        product_template = self.env["product.template"].create({
            "name": "Test Product 2",
            "is_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": product_attribute.id,
                    "value_ids": [Command.set(product_attribute.value_ids.ids)],
                })
            ],
        })

        # set a different price on the variants to differentiate them
        product_template_attribute_values = self.env["product.template.attribute.value"].search([
            ("product_tmpl_id", "=", product_template.id)
        ])

        product_template_attribute_values[0].price_extra = 10
        product_template_attribute_values[1].price_extra = 20
        product_template_attribute_values[2].price_extra = 30

        # archive first combination (first variant)
        product_template.product_variant_ids[0].active = False
        # delete second combination (which is now first variant since cache has been cleared)
        product_template.product_variant_ids[0].unlink()

        self.start_tour(
            "/shop?search=Test Product 2", "website_sale.deleted_archived_variants", login="portal"
        )

    def test_05_demo_tour_no_variant_attribute(self):
        """The goal of this test is to make sure attributes no_variant are
        correctly added to cart.

        Using "demo" to have various users in the tests.
        """
        product_attribute_no_variant = self.env["product.attribute"].create({
            "name": "No Variant Attribute",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "No Variant Value"})],
        })

        # create the template
        product_template = self.env["product.template"].create({
            "name": "Test Product 3",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": product_attribute_no_variant.id,
                    "value_ids": [Command.set(product_attribute_no_variant.value_ids.ids)],
                })
            ],
        })

        # set a price on the value
        product_template.attribute_line_ids.product_template_value_ids.price_extra = 10

        self.start_tour(
            product_template.website_url, "website_sale.no_variant_attribute", login="demo"
        )

        sol = (
            self
            .env["sale.order.line"]
            .sudo()
            .search([("product_id", "=", product_template.product_variant_id.id)])
        )
        self.assertTrue(sol)
        self.assertEqual(
            sol.product_no_variant_attribute_value_ids,
            product_template.attribute_line_ids.product_template_value_ids,
        )

    def test_07_editor_shop(self):
        self.group_user.sudo()._apply_group(self.quick_ref("product.group_product_pricelist"))
        self.env["product.pricelist"].sudo().create([
            {"name": "Base Pricelist", "selectable": True},
            {"name": "Other Pricelist", "selectable": True},
        ])
        self.start_tour(
            self.env["website"].get_client_action_url("/shop", True),
            "website_sale.shop_editor",
            login="website_user",
        )

    def test_08_portal_tour_archived_variant_multiple_attributes(self):
        """The goal of this test is to make sure that an archived variant with multiple
        attributes only disabled other options if only one is missing or all are selected.

        Using "portal" to have various users in the tests.
        """
        attributes = self.env["product.attribute"].create([
            {
                "name": "Size",
                "value_ids": [Command.create({"name": "Large"}), Command.create({"name": "Small"})],
            },
            {
                "name": "Color",
                "value_ids": [Command.create({"name": "White"}), Command.create({"name": "Black"})],
            },
            {
                "name": "Brand",
                "value_ids": [
                    Command.create({"name": "Brand A"}),
                    Command.create({"name": "Brand B"}),
                ],
            },
        ])

        product_template = self.env["product.template"].create({
            "name": "Test Product 2",
            "is_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
                for attribute in attributes
            ],
        })

        # Archive (Small, Black, Brand B) variant
        combination_to_archive = (
            product_template.attribute_line_ids.product_template_value_ids.filtered(
                lambda ptav: ptav.product_attribute_value_id.name in ("Small", "Black", "Brand B")
            )
        )
        variant_to_archive = product_template._get_variant_for_combination(combination_to_archive)
        self.assertTrue(variant_to_archive)
        variant_to_archive.sudo().action_archive()
        self.assertFalse(variant_to_archive.active)

        self.start_tour(
            product_template.website_url, "website_sale.archived_variant_multi", login="portal"
        )

    def test_09_pills_variant(self):
        """The goal of this test is to make sure that you can click anywhere on a pill
        and still trigger a variant change. The radio input be visually hidden.

        Using "portal" to have various users in the tests.
        """
        attribute_size = self.env["product.attribute"].create({
            "name": "Size",
            "create_variant": "always",
            "display_type": "pills",
            "value_ids": [Command.create({"name": "Large"}), Command.create({"name": "Small"})],
        })

        test_product = self.env["product.template"].create({
            "name": "Test Product 2",
            "is_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute_size.id,
                    "value_ids": [Command.set(attribute_size.value_ids.ids)],
                })
            ],
        })

        self.start_tour(test_product.website_url, "website_sale.pills_variant", login="portal")

    def test_10_multi_checkbox_attribute(self):
        attribute = self.env["product.attribute"].create([
            {
                "name": "Options",
                "create_variant": "no_variant",
                "display_type": "multi",
                "value_ids": [
                    Command.create({"name": "Option 1", "default_extra_price": 1, "sequence": 1}),
                    Command.create({"name": "Option 2", "sequence": 2}),
                    Command.create({"name": "Option 3", "default_extra_price": 3, "sequence": 3}),
                    Command.create({"name": "Option 4", "sequence": 4}),
                ],
            }
        ])
        product_template = self.env["product.template"].create({
            "name": "Product Multi",
            "is_published": True,
            "list_price": 750,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
            ],
        })
        # set an extra price for free attribute values on the product (nothing is free)
        self.env["product.template.attribute.value"].search([
            ("product_tmpl_id", "=", product_template.id),
            ("price_extra", "=", 0),
        ]).price_extra = 2
        # set an exclusion between option 1 and option 3
        self.env["product.template.attribute.value"].search([
            ("product_tmpl_id", "=", product_template.id),
            ("price_extra", "=", 1),
        ]).excluded_value_ids = [
            Command.link(value)
            for value in self
            .env["product.template.attribute.value"]
            .search([("product_tmpl_id", "=", product_template.id), ("price_extra", "=", 3)])
            .ids
        ]

        self.start_tour(product_template.website_url, "website_sale.multi_checkbox", login="portal")

    def test_11_shop_editor_set_product_ribbon(self):
        self.start_tour(
            self.env["website"].get_client_action_url("/shop", True),
            "website_sale.shop_editor_set_product_ribbon",
            login="admin",
        )

    def test_12_multi_checkbox_attribute_single_value(self):
        attribute = self.env["product.attribute"].create([
            {
                "name": "Toppings",
                "create_variant": "no_variant",
                "display_type": "multi",
                "value_ids": [(0, 0, {"name": "cheese"})],
            }
        ])
        product = self.env["product.template"].create({
            "name": "Burger",
            "is_published": True,
            "list_price": 750,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [(6, 0, attribute.value_ids.ids)],
                })
            ],
        })

        self.start_tour(
            product.website_url, "website_sale.multi_checkbox_single_value", login="website_user"
        )

    def test_13_shop_editor_create_and_set_product_ribbon(self):
        self.start_tour(
            self.env["website"].get_client_action_url("/shop", True),
            "website_sale.shop_editor_create_and_set_product_ribbon",
            login="admin",
        )

    def test_product_page_editor_saves_product_image_background(self):
        product = self.env["product.template"].create({
            "name": "product_with_image_background",
            "is_published": True,
            "image_1920": (
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="
            ),
        })
        self.start_tour(
            self.env["website"].get_client_action_url(product.website_url, True),
            "website_sale.product_page_image_background",
            login="admin",
        )
        website = self.env["website"].search([], limit=1)
        self.assertIn("o-color-1", website.shop_opt_products_image_bg)

    def test_shop_editor_no_alternative_products_visibility(self):
        product_no_alternative = self.env["product.template"].create({
            "name": "product_without_alternative",
            "is_published": True,
        })
        product_with_alternative = self.env["product.template"].create({
            "name": "product_with_alternative",
            "is_published": True,
            "alternative_product_ids": product_no_alternative.ids,
        })
        first_sequence = (
            self
            .env["product.template"]
            .search([], order="website_sequence ASC", limit=1)
            .website_sequence
        )
        product_with_alternative.website_sequence = first_sequence - 10
        product_no_alternative.website_sequence = first_sequence - 5
        self.start_tour(
            self.env["website"].get_client_action_url("/shop", False),
            "shop_editor_no_alternative_products_visibility_tour",
            login="admin",
        )
