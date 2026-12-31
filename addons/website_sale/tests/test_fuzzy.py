# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

from odoo.addons.http_routing.tests.common import MockRequest as HttpRoutingMockRequest
from odoo.addons.product.tests.common import ProductVariantsCommon
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.tests.common import MockRequest


@tagged("-at_install", "post_install")
class TestFuzzy(ProductVariantsCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'website.group_website_designer',  # read website to run _search_with_fuzzy
    )

    _test_user_name = 'Test Product Manager'

    def test_shop_and_search_bar_use_same_search_fields(self):
        website = self.env.ref("base.default_website")
        product_tmpl = self.env['product.template']
        expected_fields = [
            'name', 'variants_default_code', 'barcode',
            'product_variant_ids.barcode',
            'description_ecommerce', 'attribute_line_ids.value_ids.name',
            'product_tag_ids.name', 'public_categ_ids.name', 'description_sale',
        ]
        options = {
            'displayImage': False, 'displayDescription': True, 'displayExtraLink': False,
            'displayDetail': False, 'display_currency': website.currency_id, 'allowFuzzy': False,
        }

        search_detail = product_tmpl._search_get_detail(website, 'name asc', options)
        self.assertEqual(search_detail['search_fields'], expected_fields)

        with MockRequest(self.env, website=website):
            shop_domain = WebsiteSale()._get_shop_domain('unique_term', None, {})

        searched_products = product_tmpl
        for field in ('name', 'description_sale', 'description_ecommerce'):
            product = product_tmpl.create({
                'name': f'Product searched by {field}',
                field: 'unique_term',
                'is_published': True,
            })
            searched_products |= product

        product_by_reference = product_tmpl.create({
            'name': 'Product searched by reference',
            'is_published': True,
        })
        product_by_reference.product_variant_id.default_code = 'unique_term'
        searched_products |= product_by_reference

        visible_tag = self.env['product.tag'].create({
            'name': 'unique_term',
            'visible_to_customers': True,
        })
        product_by_tag = product_tmpl.create({
            'name': 'Product searched by tag',
            'is_published': True,
            'product_tag_ids': [Command.link(visible_tag.id)],
        })
        searched_products |= product_by_tag
        self.assertEqual(searched_products.filtered_domain(shop_domain), searched_products)

        for field in ('description', 'website_description'):
            product = product_tmpl.create({
                'name': f'Product not searched by {field}',
                field: 'unique_term',
                'is_published': True,
            })
            self.assertFalse(product.filtered_domain(shop_domain), f'Should not search in {field}')

        hidden_tag = self.env['product.tag'].create({
            'name': 'hidden_unique_term',
            'visible_to_customers': False,
        })
        product_by_hidden_tag = product_tmpl.create({
            'name': 'Product not searched by hidden tag',
            'is_published': True,
            'product_tag_ids': [Command.link(hidden_tag.id)],
        })
        with MockRequest(self.env, website=website):
            hidden_tag_domain = WebsiteSale()._get_shop_domain('hidden_unique_term', None, {})
        self.assertFalse(product_by_hidden_tag.filtered_domain(hidden_tag_domain))

    def test_variant_default_code(self):
        website = self.env.ref("base.default_website")

        line = self.product_template_sofa.attribute_line_ids
        value_red = line.product_template_value_ids[0]
        value_blue = line.product_template_value_ids[1]
        value_green = line.product_template_value_ids[2]
        product_red = self.product_template_sofa._get_variant_for_combination(value_red)
        product_blue = self.product_template_sofa._get_variant_for_combination(value_blue)
        product_green = self.product_template_sofa._get_variant_for_combination(value_green)
        product_red.default_code = "RED_12345"
        product_blue.default_code = "BLUE_ABCDE"
        product_green.default_code = "GREEN_98765"
        self.cr.flush()

        options = {"display_currency": True, "allowFuzzy": True}
        results_count, _, fuzzy_term = website._search_with_fuzzy(
            "product_template", "RED234", 0, 5, "name asc", options
        )
        self.assertEqual(1, results_count, "Should have found red")
        self.assertEqual("red_12345", fuzzy_term, "Should suggest red")
        results_count, _, fuzzy_term = website._search_with_fuzzy(
            "product_template", "GROEN98765", 0, 5, "name asc", options
        )
        self.assertEqual(1, results_count, "Should have found green")
        self.assertEqual("green_98765", fuzzy_term, "Should suggest green")
        results_count, _, fuzzy_term = website._search_with_fuzzy(
            "product_template", "BLUABCE", 0, 5, "name asc", options
        )
        self.assertEqual(1, results_count, "Should have found blue")
        self.assertEqual("blue_abcde", fuzzy_term, "Should suggest blue")
        results_count, _, fuzzy_term = website._search_with_fuzzy(
            "product_template", "SQWBRNZ", 0, 5, "name asc", options
        )
        self.assertEqual(0, results_count, "Should have found none")
        self.assertFalse(fuzzy_term, "Should have no suggestion")

    def test_search_products_accessibility_multi_company(self):
        company_2 = self.env["res.company"].sudo().create({"name": "test"})
        website = self.env.ref("base.default_website")
        self.product_template_sofa.sudo().company_id = company_2  # FIXME: remove the sudo()
        self.env.user.sudo().company_id = company_2

        options = {"display_currency": False, "allowFuzzy": True}
        _, results, _ = website._search_with_fuzzy(
            "product_template", "Sofa", 0, 5, "name asc", options
        )
        self.assertNotIn(self.product_template_sofa, results[0]["results"])

        self.env.user.sudo().company_ids += website.company_id
        self.product_template_sofa.sudo().company_id = website.company_id  # FIXME: remove the sudo()
        _, results, _ = website._search_with_fuzzy(
            "product_template", "Sofa", 0, 5, "name asc", options
        )
        self.assertIn(self.product_template_sofa, results[0]["results"])

        self.product_template_sofa.sudo().company_id = False  # FIXME: remove the sudo()
        _, results, _ = website._search_with_fuzzy(
            "product_template", "Sofa", 0, 5, "name asc", options
        )
        self.assertIn(self.product_template_sofa, results[0]["results"])

    def _render_search_result(self, search_term, template):
        website = self.env.ref("base.default_website")
        options = {"display_currency": website.currency_id, "allowFuzzy": False}
        _, results, _ = website.with_context(website_id=website.id)._search_with_fuzzy(
            "product_template", search_term, 0, 5, "name asc", options
        )
        with MockRequest(self.env, website=website):
            results = website._search_render_results(results, 5)
        return next(
            data
            for data in results[0]["results_data"]
            if data["id"] == template.id
        )

    def test_search_attribute_value_shows_variant_price(self):
        self.product_template_sofa.list_price = 100.0
        self.product_sofa_blue.product_template_attribute_value_ids.price_extra = 50.0
        sofa_data = self._render_search_result("blue", self.product_template_sofa)
        self.assertIn("150.00", sofa_data["price"], "Should show the blue variant's price")

    def test_search_archived_variant_attribute_value_shows_template_image(self):
        self.product_sofa_blue.action_archive()
        sofa_data = self._render_search_result("blue", self.product_template_sofa)
        self.assertEqual(
            sofa_data["image_url"],
            f"/web/image/product.template/{self.product_template_sofa.id}/image_128",
            "Should show the template's image, not another variant's",
        )

    def test_search_word_start_shows_variant_image(self):
        sofa_data = self._render_search_result("blu", self.product_template_sofa)
        self.assertEqual(
            sofa_data["image_url"],
            f"/web/image/product.product/{self.product_sofa_blue.id}/image_128",
            "Should match the start of attribute value words",
        )

    def test_search_dynamic_value_without_variant_shows_template_image(self):
        lamp = self.env["product.template"].create({
            "name": "Lamp",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": self.dynamic_attribute.id,
                    "value_ids": [Command.set(self.dynamic_attribute.value_ids.ids)],
                }),
            ],
        })
        lamp_data = self._render_search_result("lamp dyn1", lamp)
        self.assertEqual(lamp_data["image_url"], f"/web/image/product.template/{lamp.id}/image_128")

    def test_search_term_matches_whole_words_or_word_starts_best_first(self):
        fit_attribute = self.env["product.attribute"].create({
            "name": "Fit",
            "value_ids": [Command.create({"name": name}) for name in ("X-Small", "Small", "Tall")],
        })
        x_small, small, _tall = fit_attribute.value_ids
        table = self.env["product.template"].create({
            "name": "Table",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
                for attribute in (self.color_attribute, fit_attribute)
            ],
        })
        for search_term, expected_values in (
            ("t shirt", self.env["product.attribute.value"]),  # Not Tall, from one letter
            ("blu", self.color_attribute_blue),
            ("small", small | x_small),  # Small first, having no other word
        ):
            with self.subTest(search_term=search_term):
                values = table._get_search_term_attribute_values(search_term)[table]
                self.assertEqual(values.ids, expected_values.ids)

    def test_search_product_tags(self):
        """ Tests that when searching a product by its tags, we only fetch the tags visible to customers"""
        website = self.env.ref("base.default_website")
        tag1, tag2 = self.env['product.tag'].create([
            {'name': 'Some tag1'},
            {'name': 'Some tag2', 'visible_to_customers': False},
        ])
        self.product_template_sofa.product_tag_ids = tag1 + tag2
        options = {'display_currency': self.env.ref('base.EUR'), 'allowFuzzy': False}
        result_count, _, _ = website._search_with_fuzzy('product_template', 'Some tag1', 0, 5, 'name asc', options)
        self.assertEqual(result_count, 1)
        result_count, _, _ = website._search_with_fuzzy('product_template', 'Some tag2', 0, 5, 'name asc', options)
        self.assertEqual(result_count, 0)

        result_count, results, _ = website.with_context(website_id=website.id)._search_with_fuzzy('product_template', 'Some tag', 0, 5, 'name asc', options)
        self.assertEqual(result_count, 1)
        # Needed because `_get_additionnal_combination_info` uses request.pricelist & request.fiscal_position
        with HttpRoutingMockRequest(self.env, website=website) as request:
            request.pricelist = self.env['product.pricelist'].create({
                'name': 'Some pricelist',
            })
            request.fiscal_position = self.env['account.fiscal.position'].sudo().create({
                'name': 'Some fiscal postion'
            })
            results = website._search_render_results(results, 5)
            badges = results[0]['results_data'][0]['badges']
            badge_names = [badge['name'] for badge in badges]
            self.assertIn('Some tag1', badge_names)
            self.assertNotIn('Some tag2', badge_names)


@tagged('post_install', '-at_install')
class TestWebsiteSaleFuzzy(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env.registry.has_trigram:
            cls.env.cr.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
            cls.env.registry.has_trigram = True
        cls.website = cls.env.ref('base.default_website')
        cls.public_user = cls.website.user_id
        cls.valid_product = cls.env['product.template'].create({
            'name': 'FuzzyProductUnique',
            'sale_ok': True,
            'is_published': True,
        })
        # More than the 1000 pre-ranking candidate limit: if eligibility were
        # applied after ranking, these closer matches would fill the limit and
        # hide the valid product.
        cls.decoy_products = cls.env['product.template'].create([{
            'name': f'FuzzyProdcutUnique-{index:04d}',
            'sale_ok': False,
            'is_published': True,
        } for index in range(1001)])
        cls.env.flush_all()
        cls.search_options = {
            'allowFuzzy': True,
            'displayDescription': False,
            'displayDetail': False,
            'displayExtraLink': False,
            'displayImage': False,
            'display_currency': cls.website.currency_id,
        }

    def _search(self, term):
        website = self.website.with_user(self.public_user).with_context(
            website_id=self.website.id,
        )
        with MockRequest(website.env, website=website):
            return website._search_with_fuzzy(
                'product_template', term, offset=0, limit=None, order='name asc',
                options=self.search_options,
            )

    def test_fuzzy_candidates_filtered_before_ranking(self):
        count, details, fuzzy_term = self._search('FuzzyProdcutUnique')

        self.assertEqual(fuzzy_term, 'fuzzyproductunique')
        self.assertEqual(count, 1)
        self.assertEqual(details[0]['results'].ids, self.valid_product.ids)

        count, details, fuzzy_term = self._search('FuzzyProductUnique')

        self.assertFalse(fuzzy_term)
        self.assertEqual(count, 1)
        self.assertEqual(details[0]['results'].ids, self.valid_product.ids)
