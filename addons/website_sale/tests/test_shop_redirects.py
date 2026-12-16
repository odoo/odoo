# Part of Odoo. See LICENSE file for full copyright and licensing details.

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
        cls.parent_category = cls.env["product.public.category"].create({"name": "Parent"})
        cls.test_category = cls.env["product.public.category"].create({
            "name": "Test category",
            "parent_id": cls.parent_category.id,
        })
        cls.env["product.template"].create({
            "name": "Test product",
            "public_categ_ids": [Command.link(cls.test_category.id)],
            "website_published": True,
        })

    def test_website_sale_shop_redirects(self):
        slug = self.env["ir.http"]._slug

        response = self.url_open(
            f"/shop/category/{slug(self.test_category)}?some-key=some-value", allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"),
            f"/shop/category/{slug(self.parent_category)}/{slug(self.test_category)}?some-key=some-value",
        )

    def test_website_sale_shop_redirects_keep_lang(self):
        lang_fr = self.env["res.lang"].sudo()._activate_lang("fr_FR")
        set_url_code(lang_fr)
        self.website.sudo().language_ids = self.env.ref("base.lang_en") + lang_fr
        attribute = self.env["product.attribute"].create({
            "name": "Color",
            "value_ids": [Command.create({"name": name}) for name in ("Red", "Blue")],
        })
        red = attribute.value_ids[0]
        product = self.env["product.template"].create({
            "name": "Test product",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": attribute.id,
                    "value_ids": [Command.set(attribute.value_ids.ids)],
                })
            ],
        })

        slug = self.env["ir.http"]._slug
        url = f"/fr/shop/{slug(product)}?search=Red"
        response = self.url_open(url, allow_redirects=False)
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get("Location"), f"{url}&{slug(attribute)}={slug(red)}",
        )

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
                "url_from": "/shop/reload",
                "url_to": "/test/reload",
            },
        ])
        slug = self.env["ir.http"]._slug

        # These urls should not redirect since they are valid
        urls = [
            f"/test/category/{slug(self.parent_category)}",
            f"/test/category/{slug(self.test_category)}/something/{slug(self.parent_category)}",
        ]
        for url in urls:
            response = self.url_open(url, allow_redirects=False)
            self.assertEqual(response.status_code, 200)

        # /reload should still work
        response = self.make_jsonrpc_request("/test/reload", {"category": self.parent_category.id})
        self.assertTrue(response)
