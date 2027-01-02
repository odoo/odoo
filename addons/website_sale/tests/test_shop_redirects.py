# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import parse_qs, urlsplit

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.website.tests.common import set_url_code
from odoo.addons.website_sale.controllers.main import SHOP_PATH
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleShopRedirects(HttpCase, WebsiteSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_category = cls.env["product.public.category"].create({"name": "Test category"})
        cls.test_sub_category = cls.env["product.public.category"].create({
            "name": "Sub category",
            "parent_id": cls.test_category.id,
        })
        cls.test_product = cls.env["product.template"].create({
            "name": "Test product",
            "public_categ_ids": [Command.link(cls.test_sub_category.id)],
            "website_published": True,
        })

    def test_website_sale_shop_redirects(self):
        slug = self.env["ir.http"]._slug

        response = self.url_open(
            f"/shop?category={self.test_category.id}&some-key=some-value", allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
            f"/shop/category/{slug(self.test_category)}?category={self.test_category.id}&some-key=some-value",
        )

        response = self.url_open(
            f"/shop/category/{slug(self.test_sub_category)}", allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
            f"/shop/category/{slug(self.test_category)}/{slug(self.test_sub_category)}",
        )

        response = self.url_open(
            f"/shop/product/{slug(self.test_product)}?category={self.test_category.id}&some-key=some-value",
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
            f"/shop/{slug(self.test_product)}?some-key=some-value",
        )

        response = self.url_open(
            f"/shop/{slug(self.test_category)}/{slug(self.test_product)}?some-key=some-value",
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"), f"/shop/{slug(self.test_product)}?some-key=some-value",
        )

    def test_website_sale_shop_redirects_keep_lang(self):
        lang_fr = self.env["res.lang"].sudo()._activate_lang("fr_FR")
        set_url_code(lang_fr)
        self.website.sudo().language_ids = self.env.ref("base.lang_en") + lang_fr
        category_a = self.env["product.public.category"].create({"name": "Category A"})
        category_b = self.env["product.public.category"].create({"name": "Category B"})
        test_product = self._create_product(
            public_categ_ids=[Command.link(category_a.id)],
        ).product_tmpl_id
        self._create_product(public_categ_ids=[Command.link(category_b.id)])
        attribute = self.env["product.attribute"].create({
            "name": "Color",
            "value_ids": [Command.create({"name": "Red"})],
        })
        attribute_value = attribute.value_ids

        slug = self.env["ir.http"]._slug
        for url, location in (
            (
                f"/fr/shop?category={category_a.id}",
                f"/fr/shop/category/{slug(category_a)}?category={category_a.id}",
            ),
            (
                f"/fr/shop/{slug(category_b)}/{slug(test_product)}",
                f"/fr/shop/{slug(test_product)}",
            ),
            (f"/fr/shop/product/{slug(test_product)}", f"/fr/shop/{slug(test_product)}"),
            (
                f"/fr/shop?attribute_values={attribute.id}-{attribute_value.id}",
                f"/fr/shop?{slug(attribute)}={slug(attribute_value)}",
            ),
            (
                f"/fr/shop/{slug(test_product)}?attribute_values={attribute_value.id}",
                f"/fr/shop/{slug(test_product)}?{slug(attribute)}={slug(attribute_value)}",
            ),
        ):
            with self.subTest(url=url):
                response = self.url_open(url, allow_redirects=False)
                self.assertEqual(response.status_code, 301)
                self.assertURLEqual(response.headers.get("Location"), location)

    def test_product_search_redirect_selects_one_value_per_attribute(self):
        attribute = self.env["product.attribute"].create({
            "name": "Finish",
            "value_ids": [Command.create({"name": "Goldenrod"}), Command.create({"name": "Gold"})],
        })
        product = self.env["product.template"].create({
            "name": "Frame",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                }),
            ],
        })
        slug = self.env["ir.http"]._slug
        response = self.url_open(f"/shop/{slug(product)}?search=gold", allow_redirects=False)
        query = parse_qs(urlsplit(response.headers["Location"]).query)
        self.assertEqual(query[slug(attribute)], [slug(attribute.value_ids[0])])

    def test_ecommerce_product_page_url_unpublished_product(self):
        # Unpublished products should be hidden and return a 404.
        accessory_product = self.env["product.template"].create({
            "name": "Access Product",
            "is_published": False,
        })
        url = f"{SHOP_PATH}/{accessory_product.id}"
        res = self.url_open(url)
        self.assertEqual(len(res.history), 0, "Unpublished products shouldn't redirect.")
        self.assertURLEqual(res.url, url, "Unpublished products shouldn't slug the URL.")
        self.assertEqual(res.status_code, 404, "Unpublished products should return a 404 page.")

    def test_ecommerce_category_page_url_invalid_category(self):
        # Invalid category should return a 404.
        url = f"{SHOP_PATH}/category/999999"
        res = self.url_open(url)

        self.assertEqual(res.status_code, 404, "Invalid category should return a 404.")

    def test_ecommerce_url_rewrites(self):
        """
        Asserts that eCommerce urls still work properly when 308 rewritten.
        """
        self.env["website.rewrite"].sudo().create([
            {
                "name": "1",
                "redirect_type": 308,
                "url_from": "/shop/category/<model('product.public.category'):category>",
                "url_to": "/test/category/<model('product.public.category'):category>",
            },
            {
                "name": "2",
                "redirect_type": 308,
                "url_from": "/shop/category/<model('product.public.category'):_>/<model('product.public.category'):category>",
                "url_to": "/test/category/<model('product.public.category'):category>/something/<model('product.public.category'):_>",
            },
            {
                "name": "3",
                "redirect_type": 308,
                "url_from": "/shop/<model('product.template'):product>",
                "url_to": "/test/<model('product.template'):product>",
            },
            {
                "name": "4",
                "redirect_type": 308,
                "url_from": "/shop/reload",
                "url_to": "/test/reload",
            },
        ])
        slug = self.env["ir.http"]._slug

        # These urls should not redirect since they are valid
        urls = [
            f"/test/category/{slug(self.test_category)}",
            f"/test/category/{slug(self.test_sub_category)}/something/{slug(self.test_category)}",
            f"/test/{slug(self.test_product)}",
        ]
        for url in urls:
            response = self.url_open(url, allow_redirects=False)
            self.assertEqual(response.status_code, 200)

        # /reload should still work
        response = self.make_jsonrpc_request("/test/reload", {"category": self.test_category.id})
        self.assertTrue(response)
