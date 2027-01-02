# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import Form, HttpCase, tagged

from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestSearchNoResult(HttpCase, WebsiteSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'website.group_website_designer',
    )

    _test_user_name = 'Test Website Designer & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.SearchNoResult = cls.env['website.sale.search.no.result']
        cls.unagi = cls.env['product.template'].create({
            'name': '鰻の蒲焼',
            'is_published': True,
        })

    def _get_search(self, term):
        return self.SearchNoResult.with_context(active_test=False).search([('term', '=', term)])

    def test_log_search(self):
        """Terms are normalized and counted, an archived term reopens, short ones are logged."""
        self.SearchNoResult._log_search(self.website, '  X-Mas   TREE ')
        search = self._get_search('x-mas tree')
        search.action_archive()
        self.SearchNoResult._log_search(self.website, 'x-mas tree')
        self.assertEqual(search.count, 2)
        self.assertTrue(search.active, "Searching the term again without result reopens it")

        self.SearchNoResult._log_search(self.website, '寿司')
        self.assertTrue(self._get_search('寿司'), "Short words (e.g. 寿司 for sushi) are logged")

    def test_shop_logs_searches_without_results(self):
        self.url_open('/shop?search=xmas')
        self.url_open('/shop?search=XMAS')
        self.assertEqual(self._get_search('xmas').count, 2)

        self.url_open('/shop?search=鰻の蒲焼')
        self.assertFalse(self._get_search('鰻の蒲焼'), "Searches with results are not logged")

        category = self.env['product.public.category'].create({'name': "Category"})
        self.unagi.public_categ_ids = [Command.link(category.id)]
        slug = self.env['ir.http']._slug
        self.url_open(f'/shop/category/{slug(category)}?search=halloween')
        self.assertFalse(
            self._get_search('halloween'), "Searches emptied by a filter are not logged",
        )

        self.url_open('/shop?search=christmas', headers={'User-Agent': 'Googlebot/2.1'})
        self.assertFalse(self._get_search('christmas'), "Bots are not logged")

    def test_website_search_logs_searches_without_results(self):
        """The header search bar ("All" scope) goes to /website/search, a read-only route."""
        self.url_open('/website/search?search=xmas')
        self.assertEqual(self._get_search('xmas').count, 1)

        self.url_open('/website/search?search=鰻の蒲焼')
        self.assertFalse(self._get_search('鰻の蒲焼'), "Searches with results are not logged")

        self.env['website.page'].create({
            'name': 'Money',
            'type': 'qweb',
            'arch': '<t t-call="website.layout"><div>Money</div></t>',
            'key': 'website_sale.test_search_no_result_money',
            'url': '/money',
            'website_id': self.website.id,
            'is_published': True,
        })
        self.url_open('/website/search?search=money')
        self.assertEqual(
            self._get_search('money').count, 1, "Searches finding no product are logged",
        )

    def test_add_to_products(self):
        self.SearchNoResult._log_search(self.website, 'unagi')
        search = self._get_search('unagi')
        self.unagi.website_search_keywords = 'うなぎ, ウナギ'
        already_there = self.env['product.template'].create({
            'name': 'Unagi Don',
            'website_search_keywords': 'UNAGI',
            'is_published': True,
        })

        action = search.action_open_add_products()
        wizard_form = Form(self.env[action['res_model']].with_context(action['context']))
        wizard_form.product_tmpl_ids.add(self.unagi)
        wizard_form.product_tmpl_ids.add(already_there)
        action = wizard_form.save().action_add()

        self.assertEqual(action['params']['type'], 'success', "The merchant is told it worked")

        self.assertEqual(self.unagi.website_search_keywords, 'うなぎ, ウナギ, unagi')
        self.assertEqual(
            already_there.website_search_keywords, 'UNAGI', "Existing keywords are not duplicated",
        )
        self.assertFalse(search.active, "The search is archived once added to products")
