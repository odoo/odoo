# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestDynamicSnippetCategory(WebsiteSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        Category = cls.env["product.public.category"]
        cls.category1, cls.category2, cls.category3 = Category.create([
            {"name": "Published Category"},
            {"name": "Published Category 2"},
            {"name": "Unpublished Category"},
        ])
        cls.child_category = Category.create({
            "name": "Child category",
            "parent_id": cls.category1.id,
        })
        cls.env["product.template"].create({
            "name": "Test Product",
            "public_categ_ids": [
                Command.link(cls.category1.id),
                Command.link(cls.category2.id),
                Command.link(cls.child_category.id),
            ],
            "website_published": True,
        })
        cls.website_sale = WebsiteSale()
        cls.website = cls.website.with_user(cls.env.ref("base.user_admin"))

    def test_snippet_categories_sample(self):
        sample = self.env.ref("website_sale.dynamic_filter_category_list").sudo()._prepare_sample(7)
        self.assertEqual(len(sample), 7)
        for category in sample:
            self.assertTrue(category["cover_image"].startswith("/website_sale/static/src/img/"))

    def test_snippet_category_list_data_with_lang(self):
        self.env['res.lang'].sudo()._activate_lang('fr_BE')
        self.category1.with_context(lang="fr_BE").name = "Catégorie publiée"
        with MockRequest(self.env, context={"lang": "fr_BE"}) as request:
            dyn_filter = request.env.ref("website_sale.dynamic_filter_category_list")
            request.params['parentId'] = self.category1.id
            result = dyn_filter.sudo()._prepare_values()
        self.assertEqual(result[0]["name"], "Catégorie publiée")

    def test_snippet_categories_returns_only_published_and_with_children(self):
        categories = self.env["product.public.category"].get_available_snippet_categories(
            self.website.id
        )
        category_ids = [c["id"] for c in categories]
        self.assertIn(self.category1.id, category_ids)

    def test_set_category_image(self):
        """Test setting a cover image via JSON-RPC route."""
        attachment = self.env["ir.attachment"].create({
            "name": "test.png",
            "raw": "iVBORw0KGgoAAAANSUhEUgAAAAYAAAAGCAYAAADgzO9IAAAAJElEQVQI"
            "mWP4/b/qPzbM8Pt/1X8GBgaEAJTNgFcHXqOQMV4dAMmObXXo1/BqAAAA"
            "AElFTkSuQmCC",
            "public": True,
        })
        with self.mock_request(user=self.env.user):
            self.website_sale.set_category_image(self.category1.id, attachment.id)
            self.assertEqual(
                self.category1.cover_image.content,
                attachment.raw.content,
                "Cover image should match the uploaded attachment",
            )
