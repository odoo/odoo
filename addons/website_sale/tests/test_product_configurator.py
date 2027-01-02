# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.website_sale.controllers.product_configurator import (
    WebsiteSaleProductConfiguratorController,
)
from odoo.addons.website_sale.tests.common import MockRequest, WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleProductConfigurator(HttpCase, WebsiteSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
        'website.group_website_designer',  # website create/config
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.pc_controller = WebsiteSaleProductConfiguratorController()

    def test_02_variants_modal_window(self):
        """
        The objective is to verify that the data concerning the variants are well transmitted
        even when passing through a modal window (product configurator).

        We create a product with the different attributes and we will modify them.
        If the information is not correctly transmitted,
        the default values of the variants will be used (the first one).
        """
        always_attribute, dynamic_attribute, never_attribute, never_attribute_custom = self.env[
            "product.attribute"
        ].create([
            {"name": "Always attribute size", "display_type": "radio", "create_variant": "always"},
            {
                "name": "Dynamic attribute size",
                "display_type": "radio",
                "create_variant": "dynamic",
            },
            {
                "name": "Never attribute size",
                "display_type": "radio",
                "create_variant": "no_variant",
            },
            {
                "name": "Never attribute size custom",
                "display_type": "radio",
                "create_variant": "no_variant",
            },
        ])
        (
            always_S,
            always_M,
            dynamic_S,
            dynamic_M,
            never_S,
            never_M,
            never_custom_no,
            never_custom_yes,
        ) = self.env["product.attribute.value"].create([
            {"name": "S always", "attribute_id": always_attribute.id},
            {"name": "M always", "attribute_id": always_attribute.id},
            {"name": "S dynamic", "attribute_id": dynamic_attribute.id},
            {"name": "M dynamic", "attribute_id": dynamic_attribute.id},
            {"name": "S never", "attribute_id": never_attribute.id},
            {"name": "M never", "attribute_id": never_attribute.id},
            {"name": "No never custom", "attribute_id": never_attribute_custom.id},
            {
                "name": "Yes never custom",
                "attribute_id": never_attribute_custom.id,
                "is_custom": True,
            },
        ])

        product_short = self.env["product.template"].create({
            "name": "Short (TEST)",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": always_attribute.id,
                    "value_ids": [(4, always_S.id), (4, always_M.id)],
                }),
                Command.create({
                    "attribute_id": dynamic_attribute.id,
                    "value_ids": [(4, dynamic_S.id), (4, dynamic_M.id)],
                }),
                Command.create({
                    "attribute_id": never_attribute.id,
                    "value_ids": [(4, never_S.id), (4, never_M.id)],
                }),
                Command.create({
                    "attribute_id": never_attribute_custom.id,
                    "value_ids": [(4, never_custom_no.id), (4, never_custom_yes.id)],
                }),
            ],
        })

        # Add an optional product to trigger the modal window
        optional_product = self.env["product.template"].create({
            "name": "Optional product (TEST)",
            "website_published": True,
        })
        product_short.optional_product_ids = [(4, optional_product.id)]

        old_sale_order = self.env["sale.order"].search([])
        self.start_tour(product_short.website_url, "website_sale.optional_products_modal")

        # Check the name of the created sale order line
        new_sale_order = self.env["sale.order"].search([]) - old_sale_order
        new_order_line = new_sale_order.order_line
        self.assertEqual(
            new_order_line.label,
            "Short (TEST) (M always, M dynamic)"
            "\nNever attribute size: M never"
            "\nNever attribute size custom: Yes never custom: TEST",
        )

    def test_product_configurator_optional_products(self):
        """Test that the product configurator is shown if the product has optional products."""
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "optional_product_ids": [
                Command.create({"name": "Optional product", "website_published": True})
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertTrue(show_configurator)

    def test_optional_products_not_visible_on_other_websites(self):
        """Optional products assigned to a different website should not be shown."""
        second_website = self.env["website"].sudo().create({"name": "second website"})
        optional_product = self.env["product.template"].create({
            "name": "Optional product",
            "website_published": True,
            "website_id": second_website.id,
        })

        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "optional_product_ids": [Command.set(optional_product.ids)],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertFalse(show_configurator)

    def test_product_configurator_single_variant(self):
        """Test that the product configurator isn't shown if the product has a single variant."""
        attribute = self.env["product.attribute"].create({
            "name": "Attribute",
            "value_ids": [Command.create({"name": "A"})],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertFalse(show_configurator)

    def test_product_configurator_configured_with_empty_multi_checkbox(self):
        """Test that the product configurator isn't shown if the product is configured and has a
        multi-checkbox attribute with no selected values.
        """
        multi_attribute = self.env["product.attribute"].create({
            "name": "Multi-checkbox attribute",
            "display_type": "multi",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "A"}), Command.create({"name": "B"})],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": multi_attribute.id,
                    "value_ids": [Command.set(multi_attribute.value_ids.ids)],
                })
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=True
            )

        self.assertFalse(show_configurator)

    def test_product_configurator_only_no_variant_attributes(self):
        """Test that the product configurator is shown if the product isn't configured and has only
        no_variant attributes.
        """
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "No variant attribute",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "A"}), Command.create({"name": "B"})],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertTrue(show_configurator)

    def test_product_configurator_only_dynamic_attributes(self):
        """Test that the product configurator is shown if the product isn't configured and has only
        dynamic attributes.
        """
        dynamic_attribute = self.env["product.attribute"].create({
            "name": "Dynamic attribute",
            "create_variant": "dynamic",
            "value_ids": [Command.create({"name": "A"}), Command.create({"name": "B"})],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": dynamic_attribute.id,
                    "value_ids": [Command.set(dynamic_attribute.value_ids.ids)],
                })
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertTrue(show_configurator)

    def test_product_configurator_single_custom_attribute(self):
        """Test that the product configurator is shown if the product isn't configured and has a
        single custom attribute.
        """
        custom_attribute = self.env["product.attribute"].create({
            "name": "Custom attribute",
            "value_ids": [Command.create({"name": "Custom value", "is_custom": True})],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": custom_attribute.id,
                    "value_ids": [Command.set(custom_attribute.value_ids.ids)],
                })
            ],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )

        self.assertTrue(show_configurator)

    def test_product_configurator_sale_not_ok(self):
        """Test that the product configurator skips optional products which aren't `sale_ok`."""
        optional_product = self.env["product.template"].create({
            "name": "Optional product",
            "website_published": True,
            "sale_ok": False,
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "optional_product_ids": [Command.set(optional_product.ids)],
        })

        single_product_variant_dict = main_product.get_single_product_variant()

        with self.mock_request():
            show_configurator = self.pc_controller.should_show_product_configurator(
                single_product_variant_dict, main_product, is_product_configured=False
            )
            configurator_values = self.pc_controller.website_sale_product_configurator_get_values(
                product_template_id=main_product.id,
                quantity=1,
                currency_id=self.currency.id,
                so_date="2000-01-01",
                pricelist_id=None,
            )

        self.assertFalse(show_configurator)
        self.assertFalse(configurator_values["has_optional_products"])
        self.assertNotIn("products", configurator_values)
        self.assertNotIn("optional_products", configurator_values)

    def test_product_configurator_minimum_quantity(self):
        """The configurator's quantity accounts for the remaining minimum quantity."""
        self._enable_uom()
        self.product.write({
            "minimum_quantity": 8,  # The cart already contains 5 units
            "uom_ids": [Command.link(self.uom_dozen.id)],
        })
        # Optional products make the configurator open on quick add.
        self.product.optional_product_ids = self.service_product.product_tmpl_id

        def get_configurator_values(**request_kwargs):
            with self.mock_request(**request_kwargs):
                values = self.pc_controller.website_sale_product_configurator_get_values(
                    product_template_id=self.product.product_tmpl_id.id,
                    quantity=1,
                    currency_id=self.currency.id,
                    so_date="2000-01-01",
                    pricelist_id=None,
                )
            return values["products"][0]

        values = get_configurator_values()
        self.assertEqual((values["quantity"], values["minimum_qty"]), (8, 8))
        values = get_configurator_values(sale_order_id=self.cart.id)
        self.assertEqual((values["quantity"], values["minimum_qty"]), (3, 3))

        with self.mock_request(sale_order_id=self.cart.id):
            values = self.pc_controller.website_sale_product_configurator_update_combination(
                product_template_id=self.product.product_tmpl_id.id,
                ptav_ids=[],
                quantity=3,
                currency_id=self.currency.id,
                so_date="2000-01-01",
                product_uom_id=self.uom_dozen.id,
            )
        self.assertEqual(values["minimum_qty"], 1, "3 remaining units round up to 1 dozen")

    def test_product_configurator_extra_price_taxes(self):
        """Test that the product configurator applies taxes to PTAV extra prices."""
        self.website.show_line_subtotals_tax_selection = "tax_included"
        tax = self.env["account.tax"].sudo().create({"name": "Tax", "amount": 10})
        attribute = (
            self
            .env["product.attribute"]
            .sudo()
            .create({
                "name": "Attribute",
                "value_ids": [Command.create({"name": "A", "default_extra_price": 1})],
            })
        )
        product = self.env["product.template"].create({
            "name": "Product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
            ],
            "taxes_id": tax,
        })

        with self.mock_request():
            ptav_price_extra = self.pc_controller._get_ptav_price_extra(
                product.attribute_line_ids.product_template_value_ids,
                self.currency,
                datetime(2000, 1, 1),
                product,
            )

        self.assertEqual(ptav_price_extra, 1.1)

    def test_product_configurator_zero_priced(self):
        """Test that the product configurator prevents the sale of zero-priced products."""
        self.website.prevent_sale = True
        price_attribute = self.env["product.attribute"].create({
            "name": "Price",
            "value_ids": [
                Command.create({"name": "Zero-priced"}),
                Command.create({"name": "Nonzero-priced", "default_extra_price": 1}),
            ],
        })
        optional_product = self.env["product.template"].create({
            "name": "Optional product",
            "website_published": True,
            "list_price": 0,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": price_attribute.id,
                    "value_ids": [Command.set(price_attribute.value_ids.ids)],
                })
            ],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "optional_product_ids": [Command.set(optional_product.ids)],
        })
        self.start_tour(main_product.website_url, "website_sale.product_configurator_zero_priced")

    def test_product_configurator_strikethrough_price(self):
        """Test that the product configurator displays the strikethrough price correctly."""
        self.pricelist = self._enable_pricelists()
        self.env["res.config.settings"].sudo().create({
            "group_product_price_comparison": True
        }).execute()
        self.website.show_line_subtotals_tax_selection = "tax_included"
        tax = self.env["account.tax"].sudo().create({"name": "Tax", "amount": 10})
        optional_product = self.env["product.template"].create({
            "name": "Optional product",
            "website_published": True,
            "list_price": 5,
            "compare_list_price": 10,
            "taxes_id": tax,
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "list_price": 100,
            "optional_product_ids": [Command.set(optional_product.ids)],
            "taxes_id": tax,
        })
        self.pricelist.item_ids = [
            Command.create({
                "applied_on": "1_product",
                "price_discount": 50,
                "compute_price": "discount",
                "product_tmpl_id": main_product.id,
            })
        ]
        self.start_tour(
            main_product.website_url, "website_sale.product_configurator_strikethrough_price"
        )

    def test_product_configurator_strikethrough_price_uom_change(self):
        """Test that the strikethrough price is updated when changing the packaging."""
        self.env["res.config.settings"].sudo().create({
            "group_product_price_comparison": True,
            "group_uom": True,
        }).execute()
        self.env["product.template"].create({
            "name": "Packaged product",
            "website_published": True,
            "list_price": 100,
            "compare_list_price": 200,
            "uom_ids": [Command.set(self.env.ref("uom.product_uom_pack_6").ids)],
        })
        self.start_tour(
            "/shop?search=Packaged product",
            "website_sale.product_configurator_strikethrough_price_uom_change",
        )

    def test_get_product_combination_multi_attribute_with_archived_variant_and_inactive_ptav(self):
        """
        This test covers a case where a product has multiple attributes and one
        of the attribute values corresponds to an archived variant, with its
        ptav_active set to False.

        In this scenario, a valid combination should still be possible, and the
        resulting combination product must not be the archived variant.
        """
        attribute_single = self.env["product.attribute"].create({
            "name": "attribute single",
            "value_ids": [Command.create({"name": "single"})],
        })
        attribute_multi = self.env["product.attribute"].create({
            "name": "attribute multi",
            "value_ids": [
                Command.create({"name": "first"}),
                Command.create({"name": "second"}),
                Command.create({"name": "third"}),
            ],
        })
        main_product = self.env["product.template"].create({
            "name": "Main product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute_single.id,
                    "value_ids": [Command.set(attribute_single.value_ids.ids)],
                }),
                Command.create({
                    "attribute_id": attribute_multi.id,
                    "value_ids": [Command.set(attribute_multi.value_ids.ids)],
                }),
            ],
        })
        main_product.product_variant_ids.filtered(
            lambda product: product.product_template_attribute_value_ids[1].name == "first"
        ).action_archive()
        main_product.attribute_line_ids[1].product_template_value_ids[0].ptav_active = False
        with self.mock_request() as request:
            product_values = self.pc_controller._prepare_product_values(
                main_product.with_context(request.env.context),
                **{str(attribute_single.id): str(attribute_single.value_ids.id)},
            )
        is_combination_possible = product_values["combination_info"]["is_combination_possible"]
        combination_product_id = product_values["combination_info"]["product_id"]
        self.assertTrue(is_combination_possible)
        self.assertTrue(self.env["product.product"].browse(combination_product_id).active)

    def test_product_page_category_respects_current_website(self):
        """When two categories share the same name but belong to different websites, the product
        page breadcrumb should show the category accessible from the current website, not the one
        from another website.
        """
        second_website = self.env["website"].sudo().create({"name": "Second Website"})

        categ_website_1 = self.env["product.public.category"].create({
            "name": "My Category",
            "website_id": self.website.id,
        })
        categ_website_2 = self.env["product.public.category"].create({
            "name": "My Category",
            "website_id": second_website.id,
        })

        product_tmpl = self.env["product.template"].create({
            "name": "Multi Website Product",
            "website_published": True,
            "public_categ_ids": [Command.set([categ_website_1.id, categ_website_2.id])],
        })

        # On website 1, the category from website 1 should be selected.
        with MockRequest(self.website.env, website=self.website) as request:
            values = self.pc_controller._prepare_product_values(
                product_tmpl.with_context(request.env.context)
            )
        self.assertEqual(values["category"], categ_website_1)

        # On website 2, the category from website 2 should be selected.
        with MockRequest(self.website.env, website=second_website) as request:
            values = self.pc_controller._prepare_product_values(
                product_tmpl.with_context(request.env.context)
            )
        self.assertEqual(values["category"], categ_website_2)

    def test_out_of_stock_product_configurator(self):
        stock_attribute = self.env["product.attribute"].create({
            "name": "Stock",
            "value_ids": [
                Command.create({"name": "Out of stock"}),
                Command.create({"name": "In stock"}),
            ],
        })
        optional_product = (
            self
            .env["product.template"]
            .sudo()
            .create({
                "name": "Optional product",
                "website_published": True,
                "is_storable": True,
                "allow_out_of_stock_order": False,
                "attribute_line_ids": [
                    Command.create({
                        "attribute_id": stock_attribute.id,
                        "value_ids": [Command.set(stock_attribute.value_ids.ids)],
                    })
                ],
            })
        )
        main_product = (
            self
            .env["product.product"]
            .sudo()
            .create({
                "name": "Main product",
                "website_published": True,
                "is_storable": True,
                "allow_out_of_stock_order": False,
                "optional_product_ids": [Command.set(optional_product.ids)],
            })
        )
        main_product.qty_available = 10
        optional_product.product_variant_ids[1].qty_available = 10
        self.start_tour(main_product.website_url, "website_sale.product_configurator")
