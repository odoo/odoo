# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.website_sale.controllers.main import SHOP_PATH
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteSaleShopRedirects(HttpCase, WebsiteSaleCommon):

    def test_website_sale_shop_redirects(self):
        category_a = self.env['product.public.category'].create({'name': "Category A"})
        category_b = self.env['product.public.category'].create({'name': "Category B"})
        test_product = self.env['product.template'].create({
            'name': "Test product",
            'public_categ_ids': [Command.link(category_a.id)],
            'website_published': True,
        })
        # Add a different published product to category B so that it is accessible to public users
        self._create_product(website_published=True, public_categ_ids=[Command.link(category_b.id)])

        slug = self.env['ir.http']._slug

        response = self.url_open(
            f'/shop?category={category_a.id}&some-key=some-value',
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get('Location'),
            f'/shop/category/{slug(category_a)}?some-key=some-value',
        )

        response = self.url_open(
            f'/shop/product/{slug(test_product)}?category={category_a.id}&some-key=some-value',
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get('Location'),
            f'/shop/{slug(category_a)}/{slug(test_product)}?some-key=some-value',
        )

        response = self.url_open(
            f'/shop/product/{slug(test_product)}?category=test&some-key=some-value',
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get('Location'),
            f'/shop/{slug(test_product)}?some-key=some-value'
        )

        response = self.url_open(
            f'/shop/{slug(category_b)}/{slug(test_product)}?some-key=some-value',
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 301)
        self.assertURLEqual(
            response.headers.get('Location'),
            f'/shop/{slug(test_product)}?some-key=some-value',
        )

    def test_website_sale_shop_redirects_keep_lang(self):
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.website.language_ids = self.env.ref('base.lang_en') + lang_fr
        category_a = self.env['product.public.category'].create({'name': "Category A"})
        category_b = self.env['product.public.category'].create({'name': "Category B"})
        test_product = self._create_product(
            public_categ_ids=[Command.link(category_a.id)],
        ).product_tmpl_id
        unpublished_product = self._create_product(
            website_published=False, public_categ_ids=[Command.link(category_b.id)],
        ).product_tmpl_id
        self._create_product(public_categ_ids=[Command.link(category_b.id)])

        slug = self.env['ir.http']._slug
        for url, location in (
            (f'/fr/shop?category={category_a.id}', f'/fr/shop/category/{slug(category_a)}'),
            (
                f'/fr/shop/{slug(test_product)}?category={category_a.id}',
                f'/fr/shop/{slug(category_a)}/{slug(test_product)}',
            ),
            (
                f'/fr/shop/{slug(category_b)}/{slug(test_product)}',
                f'/fr/shop/{slug(test_product)}',
            ),
            (f'/fr/shop/product/{slug(test_product)}', f'/fr/shop/{slug(test_product)}'),
            (
                f'/fr/shop/{category_b.id}/{unpublished_product.id}',
                f'/fr/shop/category/{slug(category_b)}',
            ),
        ):
            with self.subTest(url=url):
                response = self.url_open(url, allow_redirects=False)
                self.assertURLEqual(response.headers.get('Location'), location)

    def test_website_sale_shop_redirects_invalid_params(self):
        self.env.ref('website_sale.filter_products_tags').active = True
        category = self.env['product.public.category'].create({'name': "Category"})
        attribute = self.env['product.attribute'].create({
            'name': "Color",
            'value_ids': [Command.create({'name': "Red"}), Command.create({'name': "Blue"})],
        })
        red, blue = attribute.value_ids
        tag = self.env['product.tag'].create({'name': "Tag"})
        product = self.env['product.template'].create({
            'name': "Test product",
            'public_categ_ids': [Command.link(category.id)],
            'attribute_line_ids': [Command.create({
                'attribute_id': attribute.id,
                'value_ids': [Command.set(attribute.value_ids.ids)],
            })],
            'product_tag_ids': [Command.link(tag.id)],
            'website_published': True,
        })

        slug = self.env['ir.http']._slug
        product_url = f'/shop/{slug(product)}'
        attribute_values = f'{attribute.id}-{red.id}'
        # %C2%B2 is '²', which `str.isdigit` accepts but `int` doesn't.
        for url, location, code in (
            ('/shop?category=abc&search=desk', '/shop?search=desk', 301),
            ('/shop?category=%C2%B2&order=list_price+desc', '/shop?order=list_price+desc', 301),
            (f'{product_url}?category=abc', product_url, 301),
            (f'/shop/product/{slug(product)}?category=%C2%B2', product_url, 301),
            (
                f'{product_url}?pricelist=0&category={category.id}',
                f'/shop/category/{slug(category)}',
                303,
            ),
            # The order could become valid, e.g. for another user or with a new field.
            ('/shop?order=abc&search=desk', '/shop?search=desk', 302),
            ('/shop?order=name%3Bdrop', '/shop', 302),
            (
                f'/shop?attribute_values={attribute_values},abc,%C2%B2&attribute_values=%C2%B2-1',
                f'/shop?attribute_values={attribute_values}',
                301,
            ),
            (
                f'{product_url}?attribute_values={red.id},{blue.id},abc,%C2%B2',
                f'{product_url}?attribute_values={red.id},{blue.id}',
                301,
            ),
            (f'{product_url}?attribute_values=abc', product_url, 301),
            (f'/shop?tags={tag.id},abc,%C2%B2', f'/shop?tags={tag.id}', 301),
            ('/shop?category=abc&order=abc&attribute_values=abc&tags=abc', '/shop', 302),
        ):
            with self.subTest(url=url):
                response = self.url_open(url, allow_redirects=False)
                self.assertEqual(response.status_code, code)
                self.assertURLEqual(response.headers.get('Location'), location)
                response = self.url_open(location, allow_redirects=False)
                self.assertEqual(response.status_code, 200, "The valid values should be kept.")

    def test_ecommerce_product_page_url_unpublished_product(self):
        # Unpublished products should be hidden and return a 404.
        accessory_product = self.env['product.template'].create({
            'name': 'Access Product',
            'is_published': False,
        })
        url = f'{SHOP_PATH}/{accessory_product.id}'
        res = self.url_open(url)
        self.assertEqual(len(res.history), 0, "Unpublished products shouldn't redirect.")
        self.assertURLEqual(res.url, url, "Unpublished products shouldn't slug the URL.")
        self.assertEqual(res.status_code, 404, "Unpublished products should return a 404 page.")

    def test_ecommerce_category_page_url_invalid_category(self):
        # Invalid category should return a 404.
        url = f'{SHOP_PATH}/category/999999'
        res = self.url_open(url)

        self.assertEqual(res.status_code, 404, "Invalid category should return a 404.")

    def test_ecommerce_product_page_url_invalid_category(self):
        # Invalid category should redirect to the canonical product page.
        accessory_product = self.env['product.template'].create({
            'name': 'Access Product',
            'is_published': True,
        })
        url = f'{SHOP_PATH}/999999/{accessory_product.id}'
        res = self.url_open(url)

        self.assertEqual(
            len(res.history),
            1,
            "Invalid category with valid product should only redirect once to the product page.",
        )
        self.assertEqual(
            res.history[0].status_code,
            303,
            "Invalid category with valid product should redirect to the product page.",
        )
        good_url = f'{SHOP_PATH}/{self.env["ir.http"]._slug(accessory_product)}'
        self.assertURLEqual(res.url, good_url)

    def test_ecommerce_category_page_url_unpublished_product(self):
        # Unpublished product should redirect to the canonical category page (if category provided).
        category = self.env['product.public.category'].create({
            'name': 'Test Category',
        })
        # Add a different published product to category so that it is accessible to public users
        self.env['product.template'].create({
            'name': 'Test Product',
            'is_published': True,
            'public_categ_ids': [
                Command.link(category.id),
            ],
        })
        accessory_product = self.env['product.template'].create({
            'name': 'Access Product',
            'public_categ_ids': [
                Command.link(category.id),
            ],
        })
        accessory_product.is_published = False
        url = f'{SHOP_PATH}/{category.id}/{accessory_product.id}'
        res = self.url_open(url)

        self.assertEqual(
            len(res.history),
            1,
            "Unpublished product with valid category should only redirect once to the category page.",
        )
        self.assertEqual(
            res.history[0].status_code,
            303,
            "Unpublished product with valid category should redirect to the category page.",
        )
        good_url = f'{SHOP_PATH}/category/{self.env["ir.http"]._slug(category)}'
        self.assertURLEqual(res.url, good_url)
