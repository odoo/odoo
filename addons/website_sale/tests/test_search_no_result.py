# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import fields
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
        """Terms are normalized, counted once per website, and short ones are ignored."""
        self.SearchNoResult._log_search(self.website, '  X-Mas   TREE ')
        self.SearchNoResult._log_search(self.website, 'x-mas tree')
        search = self._get_search('x-mas tree')
        self.assertEqual(len(search), 1)
        self.assertEqual(search.count, 2)
        self.assertEqual(search.website_id, self.website)

        other_website = self.env['website'].sudo().create({'name': "Other website"})
        self.SearchNoResult._log_search(other_website, 'x-mas tree')
        self.assertEqual(len(self._get_search('x-mas tree')), 2)
        self.assertEqual(search.count, 2)

        self.SearchNoResult._log_search(self.website, 'ab')
        self.assertFalse(self._get_search('ab'), "Terms under 3 characters are not logged")

    def test_archived_search_reopens(self):
        self.SearchNoResult._log_search(self.website, 'xmas')
        search = self._get_search('xmas')
        search.action_archive()

        self.SearchNoResult._log_search(self.website, 'xmas')
        self.assertTrue(search.active, "Searching the term again without result reopens it")
        self.assertEqual(search.count, 2)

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

        self.url_open('/shop?search=ab')
        self.assertFalse(self._get_search('ab'), "Terms under 3 characters are not logged")

    def test_website_search_logs_searches_without_results(self):
        """The header search bar ("All" scope) goes to /website/search, not /shop."""
        self.url_open('/website/search?search=xmas')
        self.url_open('/website/search?search=XMAS')
        self.assertEqual(self._get_search('xmas').count, 2)

        self.url_open('/website/search?search=鰻の蒲焼')
        self.assertFalse(self._get_search('鰻の蒲焼'), "Searches with results are not logged")

        self.url_open('/website/search?search=christmas', headers={'User-Agent': 'Googlebot/2.1'})
        self.assertFalse(self._get_search('christmas'), "Bots are not logged")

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
        wizard_form.save().action_add()

        self.assertEqual(self.unagi.website_search_keywords, 'うなぎ, ウナギ, unagi')
        self.assertEqual(
            already_there.website_search_keywords, 'UNAGI', "Existing keywords are not duplicated",
        )
        self.assertFalse(search.active, "The search is archived once added to products")

        self.url_open('/shop?search=unagi')
        self.assertFalse(search.active, "A term that now finds products does not reopen")

    def test_gc_old_searches(self):
        self.SearchNoResult._log_search(self.website, 'recent')
        self.SearchNoResult._log_search(self.website, 'forgotten')
        forgotten = self._get_search('forgotten')
        forgotten.last_search_date = fields.Datetime.now() - timedelta(days=91)

        self.SearchNoResult.sudo()._gc_old_searches()
        self.assertFalse(forgotten.exists())
        self.assertTrue(self._get_search('recent'))
