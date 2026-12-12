# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
from unittest.mock import patch

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.product.tests.common import ProductVariantsCommon
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestVariantAvailability(HttpCase, ProductVariantsCommon, WebsiteSaleCommon):
    """Test the availability data reported by `_get_attribute_exclusions` for
    attribute value muting on the product page: sold-out combinations
    and no_variant value handling.

    Availability is controlled by patching. Model-level callers patch `_is_sold_out`,
    while  `_is_sold_out` itself, the served product page and the tours patch
    `website._get_product_available_qty`, which they read.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # All attribute lines are created together so variants are generated
        # once; the sold-out variant is captured only after all lines exist.
        cls.sofa = cls.env["product.template"].create({
            "name": "Test Sofa",
            "type": "consu",
            "is_storable": True,
            "allow_out_of_stock_order": False,
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": cls.color_attribute.id,
                    "value_ids": [
                        Command.set((cls.color_attribute_red + cls.color_attribute_blue).ids)
                    ],
                }),
                Command.create({
                    "attribute_id": cls.size_attribute.id,
                    "value_ids": [Command.set((cls.size_attribute_s + cls.size_attribute_m).ids)],
                }),
                Command.create({
                    "attribute_id": cls.no_variant_attribute.id,
                    "value_ids": [Command.set(cls.no_variant_attribute.value_ids.ids)],
                }),
            ],
        })
        cls.sold_out_variant = cls._get_variant("blue", "S")
        cls.out_of_stock_ribbon = cls.quick_ref("website_sale.out_of_stock_ribbon")
        cls.out_of_stock_ribbon.sudo().assign = "out_of_stock"

    @classmethod
    def _get_variant(cls, *value_names):
        return cls.sofa.product_variant_ids.filtered(
            lambda p: (
                set(
                    p.product_template_attribute_value_ids.product_attribute_value_id.mapped("name")
                )
                == set(value_names)
            )
        )

    def _get_exclusions(self, template=None):
        template = template if template is not None else self.sofa
        return template.with_context(website_id=self.website.id)._get_attribute_exclusions()

    def _get_sold_out_combinations(self, template=None):
        return self._get_exclusions(template)["sold_out_combinations"]

    def _patch_availability(self, sold_out_variants):
        """Patch the availability seam: `sold_out_variants` have no quantity
        available, every other product has plenty.
        """
        sold_out_ids = set(sold_out_variants.ids)

        def _get_product_available_qty(_website, product, **_kwargs):
            return 0 if product.id in sold_out_ids else 10

        return patch.object(
            self.registry["website"], "_get_product_available_qty", _get_product_available_qty
        )

    def _patch_sold_out(self, sold_out_variants):
        """Patch `_is_sold_out` so that only `sold_out_variants` are sold out.

        A caller that bypasses `_is_sold_out` then fails its tests, which is what lets the
        storable, out-of-stock-order and website checks be tested once, on `_is_sold_out` and
        `_filter_sold_out`.
        """
        sold_out_ids = set(sold_out_variants.ids)

        def _is_sold_out(product):
            return product.id in sold_out_ids

        return patch.object(self.registry["product.product"], "_is_sold_out", _is_sold_out)

    # === Sold-out check ===

    def _get_sold_out_variant(self):
        return self.sold_out_variant.with_context(website_id=self.website.id)

    def test_variant_sold_out_without_available_quantity(self):
        with self._patch_availability(self.sold_out_variant):
            self.assertTrue(self._get_sold_out_variant()._is_sold_out())

    def test_variant_not_sold_out_when_selling_out_of_stock(self):
        self.sofa.sudo().allow_out_of_stock_order = True
        with self._patch_availability(self.sold_out_variant):
            self.assertFalse(self._get_sold_out_variant()._is_sold_out())

    def test_variant_not_sold_out_when_not_storable(self):
        self.sofa.sudo().is_storable = False
        with self._patch_availability(self.sold_out_variant):
            self.assertFalse(self._get_sold_out_variant()._is_sold_out())

    def test_no_variant_filtered_as_sold_out_outside_website(self):
        with self._patch_availability(self.sofa.product_variant_ids):
            self.assertFalse(self.sofa.product_variant_ids._filter_sold_out())

    # === Sold-out combinations ===

    def test_only_the_sold_out_variant_combination_reported(self):
        with self._patch_sold_out(self.sold_out_variant):
            self.assertEqual(
                self._get_sold_out_combinations(),
                [tuple(self.sold_out_variant.product_template_attribute_value_ids.ids)],
            )

    def test_no_combination_reported_while_every_variant_is_available(self):
        with self._patch_sold_out(self.env["product.product"]):
            self.assertEqual(self._get_sold_out_combinations(), [])

    def test_every_combination_reported_when_every_variant_is_sold_out(self):
        with self._patch_sold_out(self.sofa.product_variant_ids):
            self.assertCountEqual(
                self._get_sold_out_combinations(),
                [
                    tuple(v.product_template_attribute_value_ids.ids)
                    for v in self.sofa.product_variant_ids
                ],
            )

    def test_attributeless_variant_not_reported(self):
        """A sold-out variant with no PTAVs must not produce an empty tuple,
        which would client-side match every hypothetical combination."""
        simple = (
            self
            .env["product.template"]
            .sudo()
            .create({
                "name": "Simple",
                "type": "consu",
                "is_storable": True,
                "allow_out_of_stock_order": False,
                "is_published": True,
            })
        )
        with self._patch_sold_out(simple.product_variant_ids):
            self.assertEqual(self._get_sold_out_combinations(simple), [])

    # === no_variant value handling ===

    def test_no_variant_ptav_ids_reported(self):
        """PTAVs of no_variant attributes are reported so the client can
        exclude them from variant-tuple comparisons."""
        exclusions = self._get_exclusions()
        option_ptavs = self.sofa.attribute_line_ids.filtered(
            lambda line: line.attribute_id == self.no_variant_attribute
        ).product_template_value_ids
        self.assertCountEqual(exclusions["no_variant_ptav_ids"], option_ptavs.ids)

    def test_sold_out_combinations_never_contain_no_variant_values(self):
        with self._patch_sold_out(self.sofa.product_variant_ids):
            exclusions = self._get_exclusions()
        ptav_ids = {ptav_id for combo in exclusions["sold_out_combinations"] for ptav_id in combo}
        self.assertFalse(ptav_ids & set(exclusions["no_variant_ptav_ids"]))

    def test_deleted_combinations_never_contain_no_variant_values(self):
        self._get_variant("red", "M").sudo().unlink()
        exclusions = self._get_exclusions()
        ptav_ids = {ptav_id for combo in exclusions["archived_combinations"] for ptav_id in combo}
        self.assertFalse(ptav_ids & set(exclusions["no_variant_ptav_ids"]))

    # === Shop page previewer ===

    def _get_previewed_availability(self, template=None, in_website=True):
        """Return the previewed values of a template as {value name: unavailable}."""
        template = template if template is not None else self.sofa
        if in_website:
            template = template.with_context(website_id=self.website.id)
        previewed = template._get_previewed_attribute_values().get(template.id, {})
        return {
            entry["ptav"].name: entry["unavailable"] for entry in previewed.get("ptavs_data", [])
        }

    def _create_single_attribute_template(self):
        """Create a storable template whose only attribute is previewed, so that each
        value maps to exactly one variant."""
        return (
            self
            .env["product.template"]
            .sudo()
            .create({
                "name": "Test Stool",
                "type": "consu",
                "is_storable": True,
                "allow_out_of_stock_order": False,
                "website_published": True,
                "attribute_line_ids": [
                    Command.create({
                        "attribute_id": self.size_attribute.id,
                        "value_ids": [
                            Command.set((self.size_attribute_s + self.size_attribute_m).ids)
                        ],
                    })
                ],
            })
        )

    def test_previewed_value_available_while_one_variant_is_in_stock(self):
        self.color_attribute.sudo().preview_variants = "hover"
        with self._patch_sold_out(self.sold_out_variant):
            self.assertEqual(self._get_previewed_availability(), {"red": False, "blue": False})

    def test_previewed_value_unavailable_when_all_its_variants_are_sold_out(self):
        self.color_attribute.sudo().preview_variants = "hover"
        blue_variants = self._get_variant("blue", "S") + self._get_variant("blue", "M")
        with self._patch_sold_out(blue_variants):
            self.assertEqual(self._get_previewed_availability(), {"red": False, "blue": True})

    def test_previewed_value_unavailable_when_its_only_variant_is_sold_out(self):
        stool = self._create_single_attribute_template()
        self.size_attribute.sudo().preview_variants = "visible"
        small_stool = stool.product_variant_ids.filtered(
            lambda p: p.product_template_attribute_value_ids.product_attribute_value_id.name == "S"
        )
        with self._patch_sold_out(small_stool):
            self.assertEqual(self._get_previewed_availability(stool), {"S": True, "M": False})

    def _exclude_every_blue_combination(self):
        """Preview the colors and exclude blue with every size.

        :return: the blue value.
        :rtype: product.template.attribute.value
        """
        self.color_attribute.sudo().preview_variants = "hover"
        blue = self.sofa.attribute_line_ids.product_template_value_ids.filtered(
            lambda ptav: ptav.name == "blue"
        )
        sizes = self.sofa.attribute_line_ids.filtered(
            lambda line: line.attribute_id == self.size_attribute
        ).product_template_value_ids
        blue.sudo().excluded_value_ids = [Command.set(sizes.ids)]
        return blue

    def test_excluding_every_combination_of_a_value_archives_its_variants(self):
        blue = self._exclude_every_blue_combination()
        self.assertFalse(blue.ptav_product_variant_ids)

    def test_previewed_value_dropped_when_all_its_combinations_are_excluded(self):
        self._exclude_every_blue_combination()
        with self._patch_sold_out(self.env["product.product"]):
            self.assertNotIn("blue", self._get_previewed_availability())

    def _exclude_blue_small(self):
        """Preview the colors and exclude (blue, S), so (blue, M) is the only
        variant left for blue."""
        self.color_attribute.sudo().preview_variants = "hover"
        blue = self.sofa.attribute_line_ids.product_template_value_ids.filtered(
            lambda ptav: ptav.name == "blue"
        )
        small = self.sofa.attribute_line_ids.product_template_value_ids.filtered(
            lambda ptav: ptav.name == "S"
        )
        blue.sudo().excluded_value_ids = [Command.set(small.ids)]

    def test_partly_excluded_value_available_while_in_stock(self):
        """With (blue, S) excluded, blue stays buyable through (blue, M) alone."""
        self._exclude_blue_small()
        with self._patch_sold_out(self.env["product.product"]):
            self.assertEqual(self._get_previewed_availability(), {"red": False, "blue": False})

    def test_partly_excluded_value_unavailable_when_sold_out(self):
        """With (blue, S) excluded, selling out (blue, M) leaves nothing to buy in blue."""
        self._exclude_blue_small()
        with self._patch_sold_out(self._get_variant("blue", "M")):
            self.assertEqual(self._get_previewed_availability(), {"red": False, "blue": True})

    def _preview_sofa_and_stool(self):
        """Preview the sofa and a stool together, as a shop page does.

        :return: the stool, and the variants of each `_filter_sold_out` call.
        :rtype: tuple(product.template, list(product.product))
        """
        self.color_attribute.sudo().preview_variants = "hover"
        self.size_attribute.sudo().preview_variants = "visible"
        stool = self._create_single_attribute_template()
        templates = (self.sofa + stool).with_context(website_id=self.website.id)

        calls = []
        filter_sold_out = self.registry["product.product"]._filter_sold_out

        def _filter_sold_out(variants):
            calls.append(variants)
            return filter_sold_out(variants)

        with (
            self._patch_sold_out(self.sold_out_variant),
            patch.object(self.registry["product.product"], "_filter_sold_out", _filter_sold_out),
        ):
            templates._get_previewed_attribute_values()
        return stool, calls

    def test_shop_page_checks_previewed_availability_with_one_stock_query(self):
        _stool, calls = self._preview_sofa_and_stool()
        self.assertEqual(len(calls), 1)

    def test_shop_page_checks_the_variants_of_every_previewed_product(self):
        stool, calls = self._preview_sofa_and_stool()
        self.assertEqual(
            self.env["product.product"].concat(*calls),
            self.sofa.product_variant_ids + stool.product_variant_ids,
        )

    # === Landing combination ===

    def _land_on(self, *requested_names):
        """Return the variant the sofa page lands on when its URL asks for the given values."""
        slug = self.env["ir.http"]._slug
        requested = self.sofa.attribute_line_ids.product_template_value_ids.filtered(
            lambda ptav: ptav.name in requested_names
        )
        params = {
            slug(attribute): ",".join(slug(ptav.product_attribute_value_id) for ptav in ptavs)
            for attribute, ptavs in requested.grouped("attribute_id").items()
        }
        with self.mock_request() as request:
            values = WebsiteSale()._prepare_product_values(
                self.sofa.with_env(request.env), **params
            )
        return values["product_variant"]

    def test_default_variant_kept_when_it_can_be_bought(self):
        with self._patch_sold_out(self.sold_out_variant):
            self.assertEqual(self._land_on("M"), self._get_variant("red", "M"))

    def test_completion_moves_to_a_variant_that_can_be_bought(self):
        with self._patch_sold_out(self._get_variant("red", "S")):
            self.assertEqual(self._land_on("S"), self._get_variant("blue", "S"))

    def test_requested_value_kept_while_completion_moves_to_a_buyable_variant(self):
        with self._patch_sold_out(self._get_variant("blue", "S")):
            self.assertEqual(self._land_on("blue"), self._get_variant("blue", "M"))

    def test_completion_kept_when_nothing_can_be_bought(self):
        small_variants = self._get_variant("red", "S") + self._get_variant("blue", "S")
        with self._patch_sold_out(small_variants):
            self.assertEqual(self._land_on("S"), self._get_variant("red", "S"))

    def test_completion_moves_when_the_default_variant_is_archived(self):
        self._get_variant("red", "S").sudo().active = False
        with self._patch_sold_out(self.env["product.product"]):
            self.assertEqual(self._land_on("S"), self._get_variant("blue", "S"))

    def test_completion_moves_when_the_default_variant_is_deleted(self):
        self._get_variant("red", "S").sudo().unlink()
        with self._patch_sold_out(self.env["product.product"]):
            self.assertEqual(self._land_on("S"), self._get_variant("blue", "S"))

    def test_default_moves_without_requested_values(self):
        """Opening the product straight from the tile pins nothing, so the whole default
        is free to move onto the first variant that can be bought."""
        with self._patch_sold_out(self._get_variant("red", "S")):
            self.assertEqual(self._land_on(), self._get_variant("blue", "S"))

    def test_default_untouched_without_requested_values_when_all_sold_out(self):
        """Nothing to move to: the plain default is kept so the customer still gets the
        out-of-stock message and its notification form."""
        with self._patch_sold_out(self.sofa.product_variant_ids):
            self.assertEqual(self._land_on(), self._get_variant("red", "S"))

    def test_no_variant_values_survive_the_move(self):
        """Ticked no_variant values belong to no variant, so they are carried over as they
        are. The page only exposes the variant, hence the direct call."""
        sofa = self.sofa.with_context(website_id=self.website.id)
        ptavs = sofa.attribute_line_ids.product_template_value_ids
        red_small = ptavs.filtered(lambda ptav: ptav.name in ("red", "S"))
        second = ptavs.filtered(lambda ptav: ptav.name == "second")
        with self._patch_sold_out(self._get_variant("red", "S")):
            combination = sofa._get_available_combination(
                red_small + second, second + red_small.filtered(lambda ptav: ptav.name == "S")
            )
        self.assertIn(second, combination)

    # === Shop page preview image ===

    def _get_previewed_variant_ids(self, template=None):
        """Return the previewed values of a template as {value name: previewed variant id}."""
        template = template if template is not None else self.sofa
        template = template.with_context(website_id=self.website.id)
        previewed = template._get_previewed_attribute_values().get(template.id, {})
        return {
            entry["ptav"].name: int(entry["variant_image_url"].split("/")[4])
            for entry in previewed.get("ptavs_data", [])
        }

    def test_previewed_image_is_the_first_variant_by_default(self):
        self.size_attribute.sudo().preview_variants = "visible"
        small_variants = self._get_variant("red", "S") + self._get_variant("blue", "S")
        with self._patch_sold_out(self.env["product.product"]):
            self.assertEqual(self._get_previewed_variant_ids()["S"], min(small_variants.ids))

    def test_previewed_image_follows_the_variant_landed_on(self):
        self.size_attribute.sudo().preview_variants = "visible"
        with self._patch_sold_out(self._get_variant("red", "S")):
            self.assertEqual(
                self._get_previewed_variant_ids()["S"], self._get_variant("blue", "S").id
            )

    def test_previewed_image_kept_when_the_value_is_unavailable(self):
        self.size_attribute.sudo().preview_variants = "visible"
        small_variants = self._get_variant("red", "S") + self._get_variant("blue", "S")
        with self._patch_sold_out(small_variants):
            self.assertEqual(self._get_previewed_variant_ids()["S"], min(small_variants.ids))

    # === Template availability ===

    def test_template_not_sold_out_when_only_its_first_variant_is_sold_out(self):
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_id):
            self.assertFalse(sofa._is_sold_out())

    def test_template_sold_out_when_no_variant_is_left(self):
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_ids):
            self.assertTrue(sofa._is_sold_out())

    # === Ribbon ===

    def _get_sold_out_variant_ribbon(self, is_combination_possible):
        """Return the ribbon of the sold-out variant when its combination is possible or not.

        An impossible combination still resolves to a variant, an archived or excluded one.
        """
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_ids):
            return sofa._get_ribbon(
                price_vals={"is_combination_possible": is_combination_possible},
                auto_assign_ribbons=self.out_of_stock_ribbon,
                variant=self.sold_out_variant,
            )

    def test_out_of_stock_ribbon_shown_for_a_possible_sold_out_combination(self):
        self.assertEqual(
            self._get_sold_out_variant_ribbon(is_combination_possible=True),
            self.out_of_stock_ribbon,
        )

    def test_out_of_stock_ribbon_skipped_for_an_impossible_combination(self):
        self.assertFalse(self._get_sold_out_variant_ribbon(is_combination_possible=False))

    def test_out_of_stock_ribbon_skipped_while_another_variant_sells(self):
        """The shop tile stands for the product, not for the variant it happens to show:
        it must not be ribboned out of stock while another variant can be bought."""
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_id):
            self.assertFalse(sofa._get_ribbon(auto_assign_ribbons=self.out_of_stock_ribbon))

    def test_out_of_stock_ribbon_shown_when_no_variant_is_left(self):
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_ids):
            self.assertEqual(
                sofa._get_ribbon(auto_assign_ribbons=self.out_of_stock_ribbon),
                self.out_of_stock_ribbon,
            )

    def test_out_of_stock_ribbon_shown_for_the_sold_out_variant_displayed_on_the_product_page(self):
        sofa = self.sofa.with_context(website_id=self.website.id)
        with self._patch_sold_out(sofa.product_variant_id):
            self.assertEqual(
                sofa._get_ribbon(
                    auto_assign_ribbons=self.out_of_stock_ribbon, variant=sofa.product_variant_id
                ),
                self.out_of_stock_ribbon,
            )

    # === Product page CTA ===

    def _get_add_to_cart_classes(self):
        """Return the classes the product page is served with on its add-to-cart wrapper."""
        page = self.url_open(self.sofa.website_url).text
        return re.search(r'id="add_to_cart_wrap"\s+class="([^"]*)"', page).group(1).split()

    def test_sold_out_page_is_served_with_the_cta_already_hidden(self):
        """The landing combination is known server-side, so the page must not be served
        buyable and then corrected by the load-time round trip."""
        with self._patch_availability(self.sofa.product_variant_ids):
            self.assertIn("d-none", self._get_add_to_cart_classes())

    def test_buyable_page_is_served_with_the_cta_shown(self):
        with self._patch_availability(self.env["product.product"]):
            self.assertNotIn("d-none", self._get_add_to_cart_classes())

    # === Tour ===

    def test_sold_out_variant_muted_tour(self):
        """The sold-out neighbor value is struck through, follows selection,
        and survives no_variant option toggling."""
        with self._patch_availability(self.sold_out_variant):
            self.start_tour(self.sofa.website_url, "website_sale.variant_availability")

    def test_shop_click_lands_on_a_buyable_variant_tour(self):
        """Clicking a previewed value that isn't muted opens a variant that can be bought,
        not the sold-out one the default completion points at."""
        self.color_attribute.sudo().preview_variants = "visible"
        with self._patch_availability(self._get_variant("red", "S")):
            self.start_tour(
                "/shop?search=Test+Sofa", "website_sale.shop_variant_availability_landing"
            )

    def test_shop_tile_click_lands_on_a_buyable_variant_tour(self):
        """Opening the product from the tile pins no value, so the whole default moves onto
        a buyable variant, and the tile isn't ribboned while other variants sell."""
        with self._patch_availability(self._get_variant("red", "S")):
            self.start_tour(
                "/shop?search=Test+Sofa", "website_sale.shop_variant_availability_tile_landing"
            )

    def test_unavailable_previewed_value_muted_on_shop_tour(self):
        """On /shop, a previewed value with nothing left to buy is muted, while a value
        with stock left isn't, and the muted one is still a link."""
        self.color_attribute.sudo().preview_variants = "visible"
        blue_variants = self._get_variant("blue", "S") + self._get_variant("blue", "M")
        with self._patch_availability(blue_variants):
            self.start_tour("/shop?search=Test+Sofa", "website_sale.shop_variant_availability")
