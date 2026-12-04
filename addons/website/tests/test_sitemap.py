# Part of Odoo. See LICENSE file for full copyright and licensing details.

import functools
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

from lxml import html

from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.website.models.ir_http import sitemap_group


@tagged('-at_install', 'post_install')
class TestWebsiteSitemap(TransactionCase):
    def test_sitemap_page_lastmod(self):
        website = self.env.ref('base.default_website')
        website = website.with_context(website_id=website.id)

        page_url = '/test-page'
        Page = self.env['website.page']
        page = Page.create({
            'name': 'Test Page',
            'website_id': website.id,
            'url': page_url,
            'type': 'qweb',
            'arch': '<t t-call="website.layout"/>',
            'is_published': True,
        })
        View = self.env['ir.ui.view']

        def set_write_dates(page_date, view_date):
            self.env.cr.execute(
                "UPDATE website_page SET write_date = %s WHERE id = %s",
                (page_date, page.id)
            )
            self.env.cr.execute(
                "UPDATE ir_ui_view SET write_date = %s WHERE id = %s",
                (view_date, page.view_id.id)
            )
            View.invalidate_model(['write_date'])
            Page.invalidate_model(['write_date', 'view_write_date'])
            self.assertEqual(str(page.write_date), page_date)
            self.assertEqual(str(page.view_id.write_date), view_date)

        def get_sitemap_lastmod():
            pages = website._enumerate_pages()
            return next(p['lastmod'] for p in pages if p['loc'] == page_url).date()

        old_date = "2002-05-06 12:00:00"

        new_date = "2014-05-15 12:00:00"
        set_write_dates(new_date, old_date)
        self.assertEqual(str(get_sitemap_lastmod()), new_date[:10])

        new_date2 = "2015-10-01 12:00:00"
        set_write_dates(old_date, new_date2)
        self.assertEqual(str(get_sitemap_lastmod()), new_date2[:10])

    def test_sitemap_dedup_overridden_controllers(self):
        website = self.env['website'].search([], limit=1)

        # Fake router and rule to simulate two sitemap entries with and without trailing slash
        def fake_sitemap_callable(env, rule, qs):
            yield {'loc': '/dupe'}
            yield {'loc': '/dupe/'}

        class FakeEndpoint:
            routing = {'sitemap': fake_sitemap_callable}

        class FakeRule:
            endpoint = FakeEndpoint()

        class FakeRouter:
            def iter_rules(self):
                return [FakeRule()]

        # Patch routing_map to return our fake router so only our fake rules are considered
        with patch('odoo.addons.website.models.ir_http.IrHttp.routing_map', autospec=True, return_value=FakeRouter()):
            locs = list(website.with_user(website.user_id)._enumerate_pages())

        dupes = [l['loc'] for l in locs if l['loc'].startswith('/dupe')]
        # Only one entry should remain, normalized to '/dupe'
        self.assertEqual(dupes, ['/dupe'])

    def test_sitemap_callable_dedup_with_partial_and_bound(self):
        # Some routes are duplicated at runtime (e.g., when a redirect
        # is configured). The framework may clone an existing endpoint for the
        # extra rule, and 3rd-party modules sometimes wrap callables using
        # `functools.partial` to adapt them.
        # As a result, the very same sitemap generator can be referenced in two
        # different ways: once as a classic bound method (self.sitemap) and once
        # as a `functools.partial(self.sitemap)` wrapper.
        # If we were deduplicating based on the callable object identity only,
        # those two references would look different and the sitemap code could
        # run twice.
        website = self.env['website'].search([], limit=1)

        call_count = {'n': 0}  # mutable object to be used in CallableHolder.

        class CallableHolder:
            def sitemap(self, env, rule, qs):
                call_count['n'] += 1
                yield {'loc': '/once'}

        holder = CallableHolder()

        # First rule uses the bound method directly
        class EndpointBound:
            routing = {'sitemap': holder.sitemap}

        class RuleBound:
            endpoint = EndpointBound()

        # Second rule uses a partial wrapping the same bound method
        class EndpointPartial:
            routing = {'sitemap': functools.partial(holder.sitemap)}

        class RulePartial:
            endpoint = EndpointPartial()

        class FakeRouter:
            def iter_rules(self):
                return [RuleBound(), RulePartial()]

        with patch('odoo.addons.website.models.ir_http.IrHttp.routing_map', autospec=True, return_value=FakeRouter()):
            locs = list(website.with_user(website.user_id)._enumerate_pages())

        # The sitemap callable should have been executed only once
        self.assertEqual(call_count['n'], 1)
        # And the returned loc should be present (normalized already)
        self.assertIn('/once', [loc['loc'] for loc in locs])

    def test_sitemap_group_by_function_name(self):
        # An override keeps the group of the function it overrides by keeping
        # its name, without repeating @sitemap_group.
        website = self.env['website'].search([], limit=1)

        # Replaced in every route below, only its name is left to match.
        @sitemap_group('my-section')
        def fake_sitemap_items(env, rule, qs):
            yield {'loc': '/items'}

        @sitemap_group('my-section')
        def fake_sitemap_news(env, rule, qs):
            yield {'loc': '/news'}

        class Override:
            # Same name: group of the function it overrides.
            def fake_sitemap_items(env, rule, qs):
                yield {'loc': '/items-override'}

            # Other name: `pages`.
            def fake_sitemap_items_renamed(env, rule, qs):
                yield {'loc': '/items-renamed'}

        class OtherController:
            # Same name, own group: each of the two keeps its own.
            @sitemap_group('other-section')
            def fake_sitemap_news(env, rule, qs):
                yield {'loc': '/news-other'}

        sitemap_funcs = [
            Override.fake_sitemap_items,
            Override.fake_sitemap_items_renamed,
            fake_sitemap_news,
            OtherController.fake_sitemap_news,
        ]

        class FakeRouter:
            def iter_rules(self):
                return [
                    SimpleNamespace(endpoint=SimpleNamespace(routing={'sitemap': func}))
                    for func in sitemap_funcs
                ]

        with patch('odoo.addons.website.models.ir_http.IrHttp.routing_map', autospec=True, return_value=FakeRouter()):
            locs = list(website.with_user(website.user_id)._enumerate_pages())

        groups = {loc['loc']: loc['group'] for loc in locs}
        self.assertEqual(groups['/items-override'], 'my-section')
        self.assertEqual(groups['/items-renamed'], 'pages')
        self.assertEqual(groups['/news'], 'my-section')
        self.assertEqual(groups['/news-other'], 'other-section')

    def test_enumerate_pages_homepage_filtering(self):
        website = self.env.ref('base.default_website')
        homepage_url = '/custom-homepage'
        self.env['website.page'].create({
            'name': 'Custom Homepage',
            'website_id': website.id,
            'url': homepage_url,
            'type': 'qweb',
            'arch': '<t t-call="website.layout"/>',
            'is_published': True,
        })
        website.homepage_url = homepage_url

        locs_with_homepage = list(website.with_user(website.user_id)._enumerate_pages())
        locs_with_homepage_urls = [page['loc'] for page in locs_with_homepage]
        self.assertIn('/', locs_with_homepage_urls)
        self.assertIn(homepage_url, locs_with_homepage_urls)

        locs_without_homepage = list(website.with_user(website.user_id)._enumerate_pages(ignore_custom_homepage=True))
        locs_without_homepage_urls = [page['loc'] for page in locs_without_homepage]
        self.assertIn('/', locs_without_homepage_urls)
        self.assertNotIn(homepage_url, locs_without_homepage_urls)

    def test_sitemap_homepage_setting(self):
        # / shows what the homepage setting points to, not the / page.
        website = self.env.ref('base.default_website')
        with self.mock_datetime_and_now('2020-01-01'):
            self.env['website.page'].create({
                'name': 'Custom Homepage',
                'website_id': website.id,
                'url': '/custom-homepage',
                'type': 'qweb',
                'arch': '<t t-call="website.layout"/>',
                'is_published': True,
            })

        def homepage_lastmod():
            locs = website.with_user(website.user_id)._enumerate_pages(ignore_custom_homepage=True)
            return next(loc for loc in locs if loc['loc'] == '/').get('lastmod')

        website.homepage_url = '/custom-homepage'
        self.assertEqual(homepage_lastmod().strftime('%Y-%m-%d'), '2020-01-01')

        # The / page is no longer shown: unpublishing it changes nothing.
        self.env['website.page'].search([('url', '=', '/')]).is_published = False
        self.assertEqual(homepage_lastmod().strftime('%Y-%m-%d'), '2020-01-01')

        # A route set as homepage is listed without date.
        website.homepage_url = '/website/info'
        self.assertFalse(homepage_lastmod())

    def test_sitemap_group_invalid_name(self):
        with self.assertRaises(ValueError):
            sitemap_group('My Section!')(lambda env, rule, qs: None)

    def test_views_lastmod_builder_edits(self):
        website = self.env.ref('base.default_website')
        with self.mock_datetime_and_now('2020-01-01'):
            view = self.env['ir.ui.view'].create({
                'name': 'Record page',
                'type': 'qweb',
                'key': 'website.test_record_page',
                'arch': '<t t-name="website.test_record_page">'
                        '<div class="oe_structure oe_empty" id="oe_structure_test_record_page"/>'
                        '<div class="oe_structure"><p>Content</p></div>'
                        '</t>',
            })
        builder = view.with_context(website_id=website.id)

        def lastmod():
            self.env.invalidate_all()
            return website._get_views_lastmod(view)[view].strftime('%Y-%m-%d')

        # An area with an id is saved in an extension view.
        with self.mock_datetime_and_now('2021-01-01'):
            builder.save('<div class="oe_structure oe_empty" id="oe_structure_test_record_page"><p>Block</p></div>', xpath='/t/div[1]')
        self.assertEqual(lastmod(), '2021-01-01')
        self.assertEqual(view.write_date.strftime('%Y-%m-%d'), '2020-01-01')

        # Any other area is saved in this website's copy of the view.
        with self.mock_datetime_and_now('2022-01-01'):
            builder.save('<div class="oe_structure"><p>Edited</p></div>', xpath='/t/div[2]')
        self.assertEqual(lastmod(), '2022-01-01')
        self.assertEqual(view.write_date.strftime('%Y-%m-%d'), '2020-01-01')


@tagged('-at_install', 'post_install')
class TestSitemapIndex(HttpCase):
    """/sitemap.xml is an index; check it splits URLs into per-group sub-sitemaps."""

    def _open_sitemap_index(self):
        # Drop cached sitemaps so each test regenerates from the current state.
        self.env['ir.attachment'].search([('url', '=like', '/sitemap%')]).unlink()
        return html.fromstring(self.url_open('/sitemap.xml').content)

    def test_sitemap_index_splits_by_group(self):
        website = self.env.ref('base.default_website')
        page_url = '/index-split-test'
        self.env['website.page'].create({
            'name': 'Index Split Test',
            'website_id': website.id,
            'url': page_url,
            'type': 'qweb',
            'arch': '<t t-call="website.layout"/>',
            'is_published': True,
        })

        index = self._open_sitemap_index()
        locs = index.xpath('//loc/text()')
        self.assertTrue(locs, "/sitemap.xml must be an index listing sub-sitemaps")
        self.assertTrue(all(loc.endswith('.xml') for loc in locs),
                        "The index must only list sub-sitemaps, not page URLs")

        # Built by a visitor, the sub-sitemaps still reach crawlers as XML.
        pages_sitemaps = ''
        for loc in locs:
            response = self.url_open(loc)
            self.assertEqual(response.headers['Content-Type'], 'application/xml;charset=utf-8')
            self.assertNotIn('Content-Security-Policy', response.headers)
            self.assertTrue(html.fromstring(response.content).xpath('//url/loc'), f"{loc} lists no URL")
            if '-pages-' in loc:
                pages_sitemaps += response.text

        # The page URL itself lives in a sub-sitemap, not the index.
        self.assertTrue(page_url in pages_sitemaps,
                        "CMS pages must be listed in a 'pages' group sub-sitemap")

    def test_sitemap_index_lastmod(self):
        # Listings carry no date: a sub-sitemap is dated from its record pages.
        # A group over LOC_PER_SITEMAP goes on in a next file, dated on its own.
        locs = [
            {'loc': '/things', 'group': 'things'},
            {'loc': '/stuff', 'group': 'stuff'},
            {'loc': '/things/old', 'group': 'things', 'lastmod': date(2020, 1, 1)},
            {'loc': '/things/new', 'group': 'things', 'lastmod': datetime(2021, 1, 1)},
            {'loc': '/things/older', 'group': 'things', 'lastmod': date(2019, 1, 1)},
        ]
        self.patch(self.registry['website'], '_enumerate_pages', lambda website, **kwargs: iter(locs))
        with patch('odoo.addons.website.controllers.main.LOC_PER_SITEMAP', 3):
            index = self._open_sitemap_index()
        lastmods = {
            '-'.join(sitemap.findtext('loc').rsplit('-', 2)[1:]): sitemap.findtext('lastmod')
            for sitemap in index.iter('sitemap')
        }
        self.assertEqual(lastmods, {
            'things-1.xml': '2021-01-01',
            'things-2.xml': '2019-01-01',
            'stuff-1.xml': None,
        })
