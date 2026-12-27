# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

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

<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
    def test_website_sale_shop_redirects(self):
        parent_category = self.env["product.public.category"].create({"name": "Parent"})
        test_category = self.env["product.public.category"].create({
            "name": "Test category",
            "parent_id": parent_category.id,
        })
        self.env["product.template"].create({
||||||| a01869aaa7a28d94880ef16e344a08c03d3bfdbc
    def test_website_sale_shop_redirects(self):
        test_category = self.env["product.public.category"].create({"name": "Test category"})
        test_product = self.env["product.template"].create({
=======
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_category = cls.env["product.public.category"].create({"name": "Test category"})
        cls.test_sub_category = cls.env["product.public.category"].create({
            "name": "Sub category",
            "parent_id": cls.test_category.id,
        })
        cls.test_product = cls.env["product.template"].create({
>>>>>>> 0e3d0fee10d42267f5023a97e25db177e7937614
            "name": "Test product",
            "public_categ_ids": [Command.link(cls.test_sub_category.id)],
            "website_published": True,
        })

    def test_website_sale_shop_redirects(self):
        slug = self.env["ir.http"]._slug

        response = self.url_open(
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
            f"/shop/category/{slug(test_category)}?some-key=some-value", allow_redirects=False,
||||||| a01869aaa7a28d94880ef16e344a08c03d3bfdbc
            f"/shop?category={test_category.id}&some-key=some-value", allow_redirects=False
=======
            f"/shop?category={self.test_category.id}&some-key=some-value", allow_redirects=False,
>>>>>>> 0e3d0fee10d42267f5023a97e25db177e7937614
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
            f"/shop/category/{slug(parent_category)}/{slug(test_category)}?some-key=some-value",
||||||| a01869aaa7a28d94880ef16e344a08c03d3bfdbc
            f"/shop/category/{slug(test_category)}?category={test_category.id}&some-key=some-value",
=======
            f"/shop/category/{slug(self.test_category)}?category={self.test_category.id}&some-key=some-value",
>>>>>>> 0e3d0fee10d42267f5023a97e25db177e7937614
        )

<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
||||||| a01869aaa7a28d94880ef16e344a08c03d3bfdbc
        response = self.url_open(
            f"/shop/product/{slug(test_product)}?category={test_category.id}&some-key=some-value",
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
            f"/shop/{slug(test_product)}?category={test_category.id}&some-key=some-value",
        )

        response = self.url_open(
            f"/shop/{slug(test_category)}/{slug(test_product)}?some-key=some-value",
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"), f"/shop/{slug(test_product)}?some-key=some-value"
        )

    def test_website_sale_shop_redirects_keep_lang(self):
        lang_fr = self.env["res.lang"].sudo()._activate_lang("fr_FR")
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

=======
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

>>>>>>> 0e3d0fee10d42267f5023a97e25db177e7937614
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
