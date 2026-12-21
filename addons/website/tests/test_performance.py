# Part of Odoo. See LICENSE file for full copyright and licensing details.
import collections
import logging
from odoo.addons.base.tests.common import HttpCaseWithUserPortal, HttpCaseWithUserDemo
from odoo.addons.base.tests.files import PNG_RAW

from contextlib import closing

from odoo.sql_db import categorize_query
from odoo.tools import BinaryBytes, mute_logger
from odoo.tests.common import tagged


_logger = logging.getLogger(__name__)


class UtilPerf(HttpCaseWithUserPortal, HttpCaseWithUserDemo):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # remove menu containing a slug url (only website_helpdesk normally), to
        # avoid the menu cache being disabled, which would increase sql queries
        cls.env['website.menu'].search([
            ('url', '=like', '/%/%-%'),
        ]).unlink()
        # if website_livechat is installed before another module, the
        # get_livechat_channel_info add unrelated query for the current test.
        # So we disable it.
        if 'channel_id' in cls.env['website']:
            cls.env['website'].search([]).channel_id = False

    def _get_url_hot_query(self, url, query_list=False, nocache=False):
        """ This method returns the number of SQL Queries used inside a request.
        The returned query number will be the same as a "real" (outside of test
        mode) case: the method takes care of removing the extra queries related
        to the testing mode and to add the missing one from "real" use case.

        The goal is to ease the code reading and debugging of those perf testing
        methods, as one will have the same query count written in the test than
        it shows in "real" case logs.

        eg: if a page is taking X SQL query count to be loaded outside test mode
            in "real" case, the test is expected to also use X as query count
            value to be asserted/checked.

        :param str url: url to be checked
        :param bool query_list: whether the method should also return list of
            queries (without test cursor savepoint queries)
        :return: the query count plus the list of queries if ``query_list``
            is ``True``
        :rtype: int|tuple(int, list)
        """
        url += ('?' not in url and '?' or '')
        if nocache:
            url += '&nocache'

        # ensure worker is in hot state
        self.url_open(url)
        self.url_open(url)
        self.url_open(url)

        nested_profiler = self.profile(collectors=['sql'], db=False)
        with nested_profiler:
            self.registry.get_sequences(self.cr)
            self.url_open(url)

        profiler = nested_profiler._profiler__
        self.assertEqual(len(profiler.sub_profilers), 1, "we expect to have only one accessed url") # if not adapt the code below
        route_profiler = profiler.sub_profilers[0]
        route_entries = route_profiler.collectors[0].entries
        entries = profiler.collectors[0].entries + route_entries
        sql_queries = [entry['full_query'].strip() for entry in entries]
        sql_count = len(sql_queries)
        if not query_list:
            return sql_count
        return sql_count, sql_queries

    def _check_url_hot_query(self, url, expected_query_count, select_tables_perf=None, insert_tables_perf=None, nocache=False):
        query_count, sql_queries = self._get_url_hot_query(url, query_list=True, nocache=nocache)

        sql_from_tables = collections.defaultdict(int)
        sql_into_tables = collections.defaultdict(int)

        query_separator = '\n' + '-' * 100 + '\n'
        queries = query_separator.join(sql_queries)

        for query in sql_queries:
            query_type, table = categorize_query(query)
            if query_type == 'into':
                sql_into_tables[table] += 1
            elif query_type == 'from':
                sql_from_tables[table] += 1
            else:
                _logger.warning("Query type %s for query %s is not supported by _check_url_hot_query", query_type, query)

        if not select_tables_perf:
            select_tables_perf = {}
        select = {}
        for key in (sql_from_tables.keys() | select_tables_perf.keys()):
            value = sql_from_tables.get(key, 0) - select_tables_perf.get(key, 0)
            if value:
                select[key] = value

        if not insert_tables_perf:
            insert_tables_perf = {}
        insert = {}
        for key in (sql_into_tables.keys() | insert_tables_perf.keys()):
            value = sql_into_tables.get(key, 0) - insert_tables_perf.get(key, 0)
            if value:
                insert[key] = value

        if query_count != expected_query_count:
            msq = f"Expected {expected_query_count} queries but {query_count} where ran:\nDiff of select queries: {select}\nDiff of insert queries: {insert}{query_separator}{queries}{query_separator}"
            self.fail(msq)

        self.assertDictEqual(sql_from_tables, select_tables_perf, f'Select queries does not match: {select}{query_separator}{queries}{query_separator}')
        self.assertDictEqual(sql_into_tables, insert_tables_perf, f'Insert queries does not match: {insert}{query_separator}{queries}{query_separator}')


class TestStandardPerformance(UtilPerf):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.user_admin').image_1920 = BinaryBytes(PNG_RAW)

    @mute_logger('odoo.http')
    def test_10_perf_sql_img_controller(self):
        self.authenticate('demo', 'demo')
        # not published user, get the not found image placeholder
        self.env.ref('base.user_admin').sudo().website_published = False
        user_id = self.ref('base.user_admin')
        url = f'/web/image/res.users/{user_id}/image_256'
        self.assertEqual(self._get_url_hot_query(url), 7)

    @mute_logger('odoo.http')
    def test_11_perf_sql_img_controller(self):
        self.authenticate('demo', 'demo')
        self.env.ref('base.user_admin').sudo().website_published = True
        user_id = self.ref('base.user_admin')
        url = f'/web/image/res.users/{user_id}/image_256'
        select_tables_perf = {
            'orm_signaling_registry': 1,
            'res_users': 2,
            'res_partner': 1,
            'ir_attachment': 1,
        }
        self._check_url_hot_query(url, 5, select_tables_perf)

    @mute_logger('odoo.http')
    def test_20_perf_sql_img_controller_bis(self):
        website_id = self.ref('website.default_website')
        url = f'/web/image/website/{website_id}/favicon'
        select_tables_perf = {
            'orm_signaling_registry': 1,
            'website': 2,
            # 1. `_find_record()` performs an access right check through
            #    `exists()` which perform a request on the website.
            # 2. `_get_stream_from` ends up reading the requested record to
            #    give a name to the file (downloaded_name)
            'ir_attachment': 2,
            # 1. `_record_to_stream()` does a `search()`..
            # 2. ..followed by a `_read()`
        }
        self._check_url_hot_query(url, 5, select_tables_perf)

        self.authenticate('portal', 'portal')
        self._check_url_hot_query(url, 5, select_tables_perf)


class TestWebsitePerformanceCommon(UtilPerf):

    def setUp(self):
        super().setUp()
        self.page, self.menu = self._create_page_with_menu('/sql_page')

    def _create_page_with_menu(self, url):
        name = url[1:]
        website = self.env.ref('website.default_website')
        page = self.env['website.page'].create({
            'url': url,
            'name': name,
            'type': 'qweb',
            'arch': '<t name="%s" t-name="website.page_test_%s"> \
                       <t t-call="website.layout"> \
                         <div id="wrap"><div class="oe_structure"/></div> \
                       </t> \
                     </t>' % (name, name),
            'key': 'website.page_test_%s' % name,
            'is_published': True,
            'website_id': website.id,
            'track': False,
        })
        menu = self.env['website.menu'].create({
            'name': name,
            'url': url,
            'page_id': page.id,
            'website_id': website.id,
            'parent_id': website.menu_id.id
        })
        return (page, menu)


@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestWebsitePerformance(TestWebsitePerformanceCommon):

    def test_10_perf_sql_queries_page(self):
        # standard untracked website.page
        for readonly_enabled in (True, False):
            self.env.registry.test_readonly_enabled = readonly_enabled
            self.set_registry_readonly_mode(readonly_enabled)
            with self.subTest(readonly_enabled=readonly_enabled), closing(self.env.cr.savepoint()):
                select_tables_perf = {
                    'orm_signaling_registry': 1,
                    'ir_attachment': 1,
                    # `_get_serve_attachment` dispatcher fallback
                }
                expected_query_count = 2
                self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf)
                self.assertEqual(self._get_url_hot_query(self.page.url), expected_query_count)
                self.menu.unlink()  # page being or not in menu shouldn't add queries
                self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf)
                self.assertEqual(self._get_url_hot_query(self.page.url), expected_query_count)

                select_tables_perf = {
                    'orm_signaling_registry': 1,
                    'ir_attachment': 1,
                    # `_get_serve_attachment` dispatcher fallback
                    'website_page': 2,
                    # 1. `_serve_page` search page matching URL..
                    # 2. ..then reads it (`is_visible`)
                    'website': 1,
                    # menu and layout
                    'website_menu': 1,
                    'ir_ui_view': 1,
                }
                expected_query_count = 7
                self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf, nocache=True)
                self.assertEqual(self._get_url_hot_query(self.page.url, nocache=True), expected_query_count)

    def test_15_perf_sql_queries_page(self):
        # standard tracked website.page
        for readonly_enabled, cache in ((True, True), (False, True), (True, False), (False, False)):
            self.set_registry_readonly_mode(readonly_enabled)
            with self.subTest(readonly_enabled=readonly_enabled), closing(self.env.cr.savepoint()):
                select_tables_perf = {
                    'orm_signaling_registry': 1,
                    'ir_attachment': 1,
                    # `_get_serve_attachment` dispatcher fallback
                } if cache else {
                    'orm_signaling_registry': 1,
                    'ir_attachment': 1,
                    # `_get_serve_attachment` dispatcher fallback
                    'website_page': 2,
                    # 1. `_serve_page` search page matching URL..
                    # 2. ..then reads it (`is_visible`)
                    'website': 1,
                    # menu and layout
                    'website_menu': 1,
                    'ir_ui_view': 1,
                }
                expected_query_count = 2 if cache else 7
                insert_tables_perf = {}
                self.page.track = True

                self.menu.unlink()  # page being or not in menu shouldn't add queries
                self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf, insert_tables_perf, nocache=not cache)
                self.assertEqual(self._get_url_hot_query(self.page.url, nocache=not cache), expected_query_count)

    def test_20_perf_sql_queries_homepage(self):
        # homepage "/" has its own controller
        for readonly_enabled in (True, False):
            self.set_registry_readonly_mode(readonly_enabled)
            with self.subTest(readonly_enabled=readonly_enabled), closing(self.env.cr.savepoint()):
                select_tables_perf = {
                    'orm_signaling_registry': 1,
                }
                expected_query_count = 1
                insert_tables_perf = {}
                self._check_url_hot_query('/', expected_query_count, select_tables_perf, insert_tables_perf)
                self.assertEqual(self._get_url_hot_query('/'), expected_query_count)

                select_tables_perf = {
                    'orm_signaling_registry': 1,
                    'website_menu': 1,
                    # homepage controller is prefetching all menus for perf in one go
                    'website_page': 2,
                    # 1. the menu prefetching is also prefetching all menu's pages
                    # 2. find page matching the `/` url
                    'website': 1,
                    # layout
                    'ir_ui_view': 1,
                }
                expected_query_count = 6
                insert_tables_perf = {}
                self._check_url_hot_query('/', expected_query_count, select_tables_perf, insert_tables_perf, nocache=True)
                self.assertEqual(self._get_url_hot_query('/', nocache=True), expected_query_count)

    def test_30_perf_sql_queries_page_no_layout(self):
        # untrack website.page with no call to layout templates
        self.page.arch = '<div>I am a blank page</div>'

        select_tables_perf = {
            'orm_signaling_registry': 1,
            'ir_attachment': 1,
            # `_get_serve_attachment` dispatcher fallback
        }
        expected_query_count = 2
        self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf)
        self.assertEqual(self._get_url_hot_query(self.page.url), expected_query_count)

        select_tables_perf = {
            'orm_signaling_registry': 1,
            'ir_attachment': 1,
            # `_get_serve_attachment` dispatcher fallback
            'website_page': 1,
            # 1. `_serve_page` search page matching URL..
            # 2. ..then reads it (`is_visible`)
            'ir_ui_view': 1,
            # Check if `view.track` to track visitor or not
        }
        expected_query_count = 4
        self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf, nocache=True)
        self.assertEqual(self._get_url_hot_query(self.page.url, nocache=True), expected_query_count)

    def test_40_perf_sql_queries_page_multi_level_menu(self):
        # menu structure should not impact SQL requests
        _, menu_a = self._create_page_with_menu('/a')
        _, menu_aa = self._create_page_with_menu('/aa')
        _, menu_b = self._create_page_with_menu('/b')
        _, menu_bb = self._create_page_with_menu('/bb')
        self._create_page_with_menu('c')
        menu_bb.parent_id = menu_b
        menu_aa.parent_id = menu_a

        select_tables_perf = {
            'orm_signaling_registry': 1,
            'ir_attachment': 1,
            # `_get_serve_attachment` dispatcher fallback
        }
        expected_query_count = 2
        self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf)
        self.assertEqual(self._get_url_hot_query(self.page.url), expected_query_count)

        select_tables_perf = {
            'orm_signaling_registry': 1,
            'ir_attachment': 1,
            # `_get_serve_attachment` dispatcher fallback
            'website_page': 2,
            # 1. `_serve_page` search page matching URL..
            # 2. ..then reads it (`is_visible`)
            'website': 1,
            'website_menu': 1,
            'ir_ui_view': 1,
        }
        expected_query_count = 7
        self._check_url_hot_query(self.page.url, expected_query_count, select_tables_perf, nocache=True)
        self.assertEqual(self._get_url_hot_query(self.page.url, nocache=True), expected_query_count)

@tagged('-at_install', 'post_install')
class TestWebsitePerformancePost(UtilPerf):
    @mute_logger('odoo.http')
    def test_50_perf_sql_web_assets(self):
        # assets route /web/assets/..
        assets_url = self.env['ir.qweb']._get_asset_bundle('web.assets_frontend_lazy', css=False, js=True).get_links()[0]
        self.assertIn('web.assets_frontend_lazy.min.js', assets_url)
        select_tables_perf = {
            'orm_signaling_registry': 1,
            'ir_attachment': 2,
            # All 2 coming from the /web/assets and ir.binary stack
            # 1. `search() the attachment`
            # 2. `_record_to_stream` reads the other attachment fields
        }
        self._check_url_hot_query(assets_url, 3, select_tables_perf)
        self.assertEqual(self._get_url_hot_query(assets_url), 3)

    def test_perf_find_record_theme_xmlid(self):
        website = self.env.ref('website.default_website')
        website.theme_id = self.env.ref('base.module_website')
        attachment = self.env['ir.attachment'].create({
            'name': 'test_theme_image.png',
            'key': 'website.test_theme_image',
            'website_id': website.id,
            'public': True,
            'raw': PNG_RAW,
        })
        IrBinary = self.env['ir.binary'].with_user(self.user_demo).with_context(website_id=website.id)
        # warm up the caches
        IrBinary._find_record('website.test_theme_image')

        # the search on key and website_id must be done in SQL, instead of
        # reading all the attachments and filtering them in Python
        with self.assertQueries(['''
            SELECT ... FROM "ir_attachment" WHERE ... "ir_attachment"."key" ... LIMIT ...
        ''']):
            record = IrBinary._find_record('website.test_theme_image')
        self.assertEqual(record, attachment)
