# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

from odoo.http.router import root
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.base.models.ir_qweb import QWebError
from odoo.addons.base.tests.common import TransactionCaseWithUserDemo
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.controllers.main import Website
from odoo.addons.website.tests.common import set_url_code

VISIBILITY_TIMESTAMP = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp())
EXPIRED = f'data-visibility-until="{VISIBILITY_TIMESTAMP - 3600}"'
UPCOMING = f'data-visibility-from="{VISIBILITY_TIMESTAMP + 3600}"'
VISIBILITY_SECTIONS = f'''
    <section class="past" data-visibility="conditional" {EXPIRED}>past</section>
    <section class="current" data-visibility="conditional" data-visibility-from="{VISIBILITY_TIMESTAMP - 3600}" data-visibility-until="{VISIBILITY_TIMESTAMP + 3600}">current</section>
    <section class="future" data-visibility="conditional" {UPCOMING}>future</section>
    <section class="invalid" data-visibility="conditional" data-visibility-from="not-a-timestamp">invalid</section>
    <section class="not-conditional" {EXPIRED}>not conditional</section>
'''


class TestQweb(TransactionCaseWithUserDemo):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_demo.group_ids = cls.env.ref('base.group_user')

    def mock_visibility_now(self, timestamp):
        return self.mock_datetime_and_now(datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None))

    def assert_visibility_datetime_range(self, render, keep_all_keys):
        """ Check the rendering of `VISIBILITY_SECTIONS` at
        `VISIBILITY_TIMESTAMP`. ``render`` gets a context and returns the
        rendered HTML. With an empty context, the out-of-range elements must
        not be in the HTML. For each key of ``keep_all_keys``, set this key to
        True in the context: all the elements must be in the HTML. """
        with self.mock_visibility_now(VISIBILITY_TIMESTAMP):
            # Without branding, the past and future elements are not in the HTML
            rendered = render({})
            self.assertNotIn('class="past"', rendered)
            self.assertIn('class="current"', rendered)
            self.assertNotIn('class="future"', rendered)
            self.assertIn('class="invalid"', rendered)
            self.assertIn('class="not-conditional"', rendered)

            for key in keep_all_keys:
                with self.subTest(key=key):
                    rendered = render({key: True})
                    for name in ('past', 'current', 'future', 'invalid', 'not-conditional'):
                        self.assertIn(f'class="{name}"', rendered)

    def test_qweb_post_processing_att(self):
        website = self.env.ref('base.default_website')
        t = self.env['ir.ui.view'].create({
            'name': 'test',
            'type': 'qweb',
            'arch_db': '''<t t-name="attr-escaping">
                <img src="http://test.external.img/img.png"/>
                <img t-att-src="url"/>
            </t>'''
        })
        result = """
                <img src="http://test.external.img/img.png" loading="lazy"/>
                <img src="http://test.external.img/img2.png" loading="lazy"/>
            """
        rendered = self.env['ir.qweb']._render(t.id, {'url': 'http://test.external.img/img2.png'}, website_id=website.id)
        self.assertEqual(rendered.strip(), result.strip())

    def test_render_context_website(self):
        self.env['ir.ui.view'].create({
            'name': 'test',
            'type': 'qweb',
            'key': 'website.dummy',
            'arch_db': '<t t-name="dummy"><span>Stuff</span></t>'
        })
        template = self.env['ir.ui.view'].create({
            'name': 'test',
            'type': 'qweb',
            'key': 'root',
            'arch_db': '''<t t-name="root"><div><t t-call="website.dummy"/></div></t>'''
        })

        result = """<div><span>Stuff</span></div>"""

        rendered = self.env['ir.qweb']._render(template.id)
        self.assertEqual(rendered.strip(), result.strip(), 'First rendering (without website_id)')

        rendered = self.env['ir.qweb'].with_context(website_id=self.ref('base.default_website'))._render(template.id)
        self.assertEqual(rendered.strip(), result.strip(), 'Second rendering (with website_id=default)')

        rendered = self.env['ir.qweb'].with_context(website_id=None)._render(template.id)
        self.assertEqual(rendered.strip(), result.strip(), 'Third rendering (with website_id=None)')

        rendered = self.env['ir.qweb'].with_context(website_id=self.ref('base.default_website'))._render(template.id)
        self.assertEqual(rendered.strip(), result.strip(), 'Fourth rendering (with website_id=default)')

    def test_render_visibility_datetime_range(self):
        view = self.env['ir.ui.view'].create({
            'name': 'test',
            'type': 'qweb',
            'arch_db': f'<t t-name="visibility-datetime-range"><div>{VISIBILITY_SECTIONS}</div></t>',
        })
        QWeb = self.env['ir.qweb'].with_context(website_id=self.ref('base.default_website'))
        # Keep all the elements when branding is active, when the view is
        # rendered as a snippet for the snippets panel, or when the view is
        # rendered as the source of a new page (custom page template).
        self.assert_visibility_datetime_range(
            lambda context: QWeb.with_context(**context)._render(view.id),
            ['inherit_branding', 'edit_translations', 'rendering_bundle', 'rendering_new_page_template'],
        )

    def test_render_visibility_datetime_range_with_condition(self):
        QWeb = self.env['ir.qweb'].with_context(website_id=self.ref('base.default_website'))
        cases = [
            f'<section data-visibility="conditional" {EXPIRED} t-if="True"/>',
            f'<t t-if="False"/><section data-visibility="conditional" {EXPIRED} t-elif="True"/>',
            f'<t t-if="False"/><section data-visibility="conditional" {EXPIRED} t-else=""/>',
        ]
        for node in cases:
            view = self.env['ir.ui.view'].create({
                'name': 'test',
                'type': 'qweb',
                'arch_db': f'<t t-name="visibility-datetime-range-condition"><div>{node}</div></t>',
            })
            for context in ({}, {'inherit_branding': True}):
                with self.subTest(node=node, context=context):
                    with self.assertRaises(QWebError) as error:
                        QWeb.with_context(**context)._render(view.id)
                    self.assertIsInstance(error.exception.__cause__, SyntaxError)

    def test_html_field_visibility_datetime_range_tail(self):
        r = f'data-visibility="conditional" data-visibility-from="{VISIBILITY_TIMESTAMP - 3600}" data-visibility-until="{VISIBILITY_TIMESTAMP + 3600}"'
        # A list of possible combinations to check if tails are preserved or dropped correctly
        # (html, expected when outside range)
        cases = [
            # first child, parent without text
            (
                f'<p><b {r}>x</b>tail</p>',
                '<p>tail</p>',
            ),
            # first child, parent with text
            (
                f'<p>text<b {r}>x</b>tail</p>',
                '<p>texttail</p>',
            ),
            # previous sibling without tail
            (
                f'<p><i>i</i><b {r}>x</b>tail</p>',
                '<p><i>i</i>tail</p>',
            ),
            # previous sibling with tail
            (
                f'<p><i>i</i>text<b {r}>x</b>tail</p>',
                '<p><i>i</i>texttail</p>',
            ),
            # previous sibling is a comment
            (
                f'<p><!-- c --><b {r}>x</b>tail</p>',
                '<p><!-- c -->tail</p>',
            ),
            # no tail
            (
                f'<p><i>i</i><b {r}>x</b></p>',
                '<p><i>i</i></p>',
            ),
            # consecutive elements with a range
            (
                f'<p>text<b {r}>x</b>one<b {r}>y</b>two</p>',
                '<p>textonetwo</p>',
            ),
            # element with a range directly in the field value
            (
                f'<section {r}>x</section><p>after</p>',
                '<p>after</p>',
            ),
            # element with a range inside an element with a range
            (
                f'<p>text<span {r}>a<b {r}>x</b>inner</span>tail</p>',
                '<p>texttail</p>',
            ),
            # element with a range inside an element without a range
            (
                f'<p><span>a<b {r}>x</b>inner</span>tail</p>',
                '<p><span>ainner</span>tail</p>',
            ),
        ]
        HtmlConverter = self.env['ir.qweb.field.html']
        for value, expected_if_outside_range in cases:
            with self.subTest(value=value):
                with self.mock_visibility_now(VISIBILITY_TIMESTAMP + 7200):
                    self.assertEqual(HtmlConverter.value_to_html(value, {}), expected_if_outside_range)
                with self.mock_visibility_now(VISIBILITY_TIMESTAMP):
                    self.assertEqual(HtmlConverter.value_to_html(value, {}), value)

    def test_render_html_field_visibility_datetime_range(self):
        menu = self.env['website.menu'].create({
            'name': 'Mega menu',
            'website_id': self.ref('base.default_website'),
            'mega_menu_content': VISIBILITY_SECTIONS,
        })
        view = self.env['ir.ui.view'].create({
            'name': 'test',
            'type': 'qweb',
            'arch_db': '<t t-name="visibility-datetime-range-field"><div t-field="menu.mega_menu_content"/></t>',
        })
        QWeb = self.env['ir.qweb'].with_context(website_id=self.ref('base.default_website'))
        # Keep all the elements when branding is active, or when the field is
        # rendered as part of a snippet for the snippets panel or as part of a
        # new page template.
        self.assert_visibility_datetime_range(
            lambda context: QWeb.with_context(**context)._render(view.id, {'menu': menu}),
            ['inherit_branding', 'edit_translations', 'rendering_bundle', 'rendering_new_page_template'],
        )

    def test_custom_page_template_visibility_datetime_range(self):
        view = self.env['ir.ui.view'].create({
            'name': 'Custom Page Template Visibility',
            'type': 'qweb',
            'key': 'test.custom_page_template_visibility',
            'arch_db': f'<t t-name="test.custom_page_template_visibility"><div id="wrap">{VISIBILITY_SECTIONS}</div></t>',
        })
        self.env['website.page'].create({
            'view_id': view.id,
            'url': '/custom-page-template-visibility',
            'is_new_page_template': True,
        })
        with self.mock_visibility_now(VISIBILITY_TIMESTAMP), \
                MockRequest(self.env, website=self.env.ref('base.default_website')):
            groups = Website().get_new_page_templates()
        custom_group = next(group for group in groups if group['id'] == 'custom')
        template = next(
            template for template in custom_group['templates']
            if template['key'] == 'test.custom_page_template_visibility'
        )
        # The new page must get also the elements that are out of their
        # visibility datetime range.
        template_html = template['template']
        for name in ('past', 'current', 'future', 'invalid', 'not-conditional'):
            self.assertIn(f'class="{name}"', template_html)

    def test_render_query_count(self):
        """
        see also test_call_query_count test in base/tests/test_queb.py
        """
        IrUiView = self.env['ir.ui.view']
        IrUiView.create({
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_unused',
            'arch_db': '''<span>unused</span>''',
        })
        header_0 = IrUiView.create({
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_header_0',
            'arch_db': '''<span>0</span>''',
        })
        IrUiView.create([{  # website_id=default
            'name': 'test',
            'type': 'qweb',
            'website_id': self.ref('base.default_website'),
            'key': 'base.testing_header_1',
            'arch_db': '''<span>WITH WEBSITE</span>''',
        }, {  # same key but website_id=False
            'name': 'test',
            'type': 'qweb',
            'website_id': False,
            'key': 'base.testing_header_1',
            'arch_db': '''<span>NO WEBSITE</span>''',
        }, {
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_header',
            'arch_db': f'''<t t-name="base.testing_header">
                <t t-call="{header_0.id}"/>
                    <header>header</header>
                <t t-call="base.testing_header_1"/>
            </t>''',
        }, {
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_footer_0',
            'arch_db': '''<span>0</span>''',
        }, {
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_footer_1',
            'arch_db': '''<span>1</span>''',
        }, {  # website_id=False
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_footer',
            'arch_db': '''<t t-name="base.testing_footer">
                <t t-call="base.testing_footer_0"/>
                    <footer>footer</footer>
                <t t-call="base.testing_footer_1"/>
            </t>''',
        }, {  # website_id=default
            'name': 'test',
            'type': 'qweb',
            'website_id': self.ref('base.default_website'),
            'key': 'base.testing_footer',
            'arch_db': '''<t t-name="base.testing_footer">
                <t t-call="base.testing_footer_0"/>
                    <footer>footer WITH WEBSITE</footer>
                <t t-call="base.testing_footer_1"/>
            </t>''',
        }, {
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_layout',
            'arch_db': '''<t t-name="base.testing_layout">
                <section>
                    <div id="header"><t t-call="base.testing_header"/></div>
                    <article><t t-out="0"/></article>
                    <div id="footer"><t t-call="base.testing_footer"/></div>
                </section>
            </t>''',
        }])
        view = IrUiView.create({
            'name': 'test',
            'type': 'qweb',
            'key': 'base.testing_content',
            'arch_db': '''<t t-call="base.testing_layout"><div><t t-call="base.testing_header_0"/><t t-out="doc"/></div></t>''',
        })
        website = self.env.ref('base.default_website')
        other_website = self.env['website'].create({'name': 'testing'})

        expected = """
                <section>
                    <div id="header"><span>0</span>
                    <header>header</header><span>NO WEBSITE</span></div>
                    <article><div><span>0</span>%s</div></article>
                    <div id="footer"><span>0</span>
                    <footer>footer</footer><span>1</span></div>
                </section>"""

        expected_website = """
                <section>
                    <div id="header"><span>0</span>
                    <header>header</header><span>WITH WEBSITE</span></div>
                    <article><div><span>0</span>%s</div></article>
                    <div id="footer"><span>0</span>
                    <footer>footer WITH WEBSITE</footer><span>1</span></div>
                </section>"""

        env = self.env(user=self.user_demo, context={
            'lang': 'en_US',
            'website_id': other_website.id,
            'minimal_qcontext': True,
            'cookies_allowed': True,
        })

        # add some website information in cache (default website, lang...)
        env['ir.qweb']._render('base.testing_unused')
        with MockRequest(env, website=website) as request:
            # SELECT res_lang
            # SELECT ir_attachment from res.lang
            # SELECT website.id from domain
            # SELECT website.id ORDER BY sequence (without WHERE)
            request.env['ir.qweb']._render('base.testing_unused')

        # do not count those fetching queries
        env.user.fetch(['name'])
        website.with_env(env).fetch(['name'])
        other_website.with_env(env).fetch(['name'])

        def invalidate(*args):
            if 'templates' in args:
                env.transaction.invalidate_ormcache('templates')
            if 'view' in args:
                IrUiView.invalidate_model()

        def check(template, name, queries):
            init = env.cr.sql_log_count
            value = str(env['ir.qweb']._render(template, {'doc': name}))
            self.assertEqual(value, expected % name)
            self.assertEqual(env.cr.sql_log_count - init, queries, f'Maximum queries: {queries}')

        def check_website(template, name, queries):
            init = env.cr.sql_log_count
            with MockRequest(env, website=website) as request:
                value = str(request.env['ir.qweb']._render(template, {'doc': name}))
            self.assertEqual(value, expected_website % name)
            self.assertEqual(env.cr.sql_log_count - init, queries, f'Maximum queries: {queries}')

        # SELECT visibility (from _render) + fields from in cache
        # 'base.testing_content'
        #     SELECT RECURSIVE arch combine
        # 'base.testing_layout', 'base.testing_header_0'
        #     SELECT id + fields from (xmlid + website_id)
        #     SELECT RECURSIVE arch combine
        # 'base.testing_header', 'base.testing_footer'
        #     SELECT id + fields from (xmlid + website_id)
        #     SELECT RECURSIVE arch combine
        # 'base.testing_header_1', 'base.testing_footer_0', 'base.testing_footer_1'
        #     SELECT id + fields from (xmlid + website_id)
        #     SELECT RECURSIVE arch combine

        FIRST_SEARCH_FETCH = 1  # instead of the first SELECT visibility
        OTHER_SEARCH_FETCH = 3  # "SELECT id + fields from xmlid"
        ARCH_COMBINE = 4  # SELECT RECURSIVE arch combine

        invalidate('templates', 'view')
        check('base.testing_content', 'test-cold-0',
              FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        invalidate('templates', 'view')
        check_website('base.testing_content', 'test-cold-0',
                      FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        check('base.testing_content', 'test-cold-0',
              FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        check('base.testing_content', 'test-hot-0', 0)

        check_website('base.testing_content', 'test-hot-0', 0)

        check('base.testing_content', 'test-hot-1', 0)

        check_website('base.testing_content', 'test-hot-1', 0)

        invalidate('view')
        check('base.testing_content', 'test-hot-2', 0)

        invalidate('view')
        check_website('base.testing_content', 'test-hot-2', 0)

        check(view.id, 'test-hot-id', 0)

        check_website(view.id, 'test-hot-id', 0)

        # like 'test-cold-0'
        invalidate('templates')
        check(view.id, 'test-cold-id-1',
              FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        invalidate('templates')
        check(view.id, 'test-cold-id-1',
              0 + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 7

        invalidate('templates')
        check_website(view.id, 'test-cold-id-1',
                      0 + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 7

        # like 'test-cold-0' the first search query is replaced by a fetching
        invalidate('templates', 'view')
        check_website(view.id, 'test-cold-id-2',
                      FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        invalidate('templates', 'view')
        check(view.id, 'test-cold-id-2',
              FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        env = self.env(user=self.user_demo, context={
            'lang': 'en_US',
            'minimal_qcontext': True,
            'cookies_allowed': True,
        })

        # like 'test-cold-0'
        invalidate('templates')
        check('base.testing_content', 'test-cold-1',
              FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        invalidate('templates')
        check_website('base.testing_content', 'test-cold-1',
                      FIRST_SEARCH_FETCH + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 8

        # like 'test-cold-0'
        invalidate('templates')
        check_website(view.id, 'test-cold-id-3',
                      0 + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 7

        invalidate('templates')
        check(view.id, 'test-cold-id-3',
              0 + OTHER_SEARCH_FETCH + ARCH_COMBINE)  # 7


class TestQwebProcessAtt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_url_code(cls.env.ref('base.lang_fr'))
        cls.website = cls.env.ref('base.default_website')
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.website.language_ids = cls.env.ref('base.lang_en') + cls.env.ref('base.lang_fr')
        cls.website.default_lang_id = cls.env.ref('base.lang_en')
        cls.website.cdn_activated = True
        cls.website.cdn_url = "http://test.cdn"
        cls.website.cdn_filters = "^(/[a-z]{2}_[A-Z]{2})?/a$\n^(/[a-z]{2})?/a$\n^/b$"

    def _test_att(self, env, url, expect, tag='a', attribute='href'):
        self.assertEqual(
            env['ir.qweb']._post_processing_att(tag, {attribute: url}),
            expect
        )

    def test_process_att_no_request(self):
        # no request so no URL rewriting
        self._test_att(self.env, '/', {'href': '/'})
        self._test_att(self.env, '/en', {'href': '/en'})
        self._test_att(self.env, '/fr', {'href': '/fr'})
        # no URL rewritting for CDN
        self._test_att(self.env, '/a', {'href': '/a'})

    def test_process_att_no_website(self):
        with MockRequest(self.env) as request:
            # no website so URL rewriting
            self._test_att(request.env, '/', {'href': '/'})
            self._test_att(request.env, '/en', {'href': '/en'})
            self._test_att(request.env, '/fr', {'href': '/fr'})
            # no URL rewritting for CDN
            self._test_att(request.env, '/a', {'href': '/a'})

    def test_process_att_monolang_route(self):
        with MockRequest(self.env, website=self.website, multilang=False) as request:
            # lang not changed in URL but CDN enabled
            self._test_att(request.env, '/a', {'href': 'http://test.cdn/a'})
            self._test_att(request.env, '/en/a', {'href': 'http://test.cdn/en/a'})
            self._test_att(request.env, '/b', {'href': 'http://test.cdn/b'})
            self._test_att(request.env, '/en/b', {'href': '/en/b'})

    def test_process_att_no_request_lang(self):
        with MockRequest(self.env, website=self.website) as request:
            self._test_att(request.env, '/', {'href': '/'})
            self._test_att(request.env, '/en/', {'href': '/'})
            self._test_att(request.env, '/fr/', {'href': '/fr/'})
            self._test_att(request.env, '/fr', {'href': '/fr'})

    def test_process_att_with_request_lang(self):
        with MockRequest(self.env, website=self.website, context={'lang': 'fr_FR'}) as request:
            self._test_att(request.env, '/', {'href': '/fr'})
            self._test_att(request.env, '/en/', {'href': '/'})
            self._test_att(request.env, '/fr/', {'href': '/fr/'})
            self._test_att(request.env, '/fr', {'href': '/fr'})

    def test_process_att_matching_cdn_and_lang(self):
        with MockRequest(self.env, website=self.website) as request:
            # lang prefix is added before CDN
            self._test_att(request.env, '/a', {'href': 'http://test.cdn/a'})
            self._test_att(request.env, '/en/a', {'href': 'http://test.cdn/a'})
            self._test_att(request.env, '/fr/a', {'href': 'http://test.cdn/fr/a'})
            self._test_att(request.env, '/b', {'href': 'http://test.cdn/b'})
            self._test_att(request.env, '/en/b', {'href': 'http://test.cdn/b'})
            self._test_att(request.env, '/fr/b', {'href': '/fr/b'})

    def test_process_att_srcset(self):
        with MockRequest(self.env, website=self.website) as request:
            self._test_att(
                request.env,
                '/a 750w, /b 1080w, /c 1280w',
                {'srcset': 'http://test.cdn/a 750w, http://test.cdn/b 1080w, /c 1280w', 'loading': 'lazy'},
                tag='img', attribute='srcset',
            )
            self._test_att(
                request.env,
                '/a',
                {'imagesrcset': 'http://test.cdn/a'},
                tag='link', attribute='imagesrcset',
            )
            self._test_att(
                request.env,
                '/a 1x, , /b 2x',
                {'srcset': 'http://test.cdn/a 1x, http://test.cdn/b 2x', 'loading': 'lazy'},
                tag='img', attribute='srcset',
            )
            data_url = 'data:image/png;base64,AAAA'
            self._test_att(
                request.env,
                data_url,
                {'srcset': data_url, 'loading': 'lazy'},
                tag='img', attribute='srcset',
            )

    def test_process_att_no_route(self):
        with MockRequest(self.env, website=self.website, context={'lang': 'fr_FR'}, routing=False) as request:
            # default on multilang=True if route is not /{module}/static/
            self._test_att(request.env, '/web/static/hi', {'href': '/web/static/hi'})
            self._test_att(request.env, '/my-page', {'href': '/fr/my-page'})

    def test_process_att_url_crap(self):
        with MockRequest(self.env, website=self.website) as request:
            match = root.get_db_router.return_value.bind.return_value.match
            # #{fragment} is stripped from URL when testing route
            self._test_att(request.env, '/x#y?z', {'href': '/x#y?z'})
            match.assert_called_with('/x', method='POST', query_args=None)

            match.reset_calls()
            self._test_att(request.env, '/x?y#z', {'href': '/x?y#z'})
            match.assert_called_with('/x', method='POST', query_args='y')

    def test_process_att_direct_output(self):
        """ Only the dynamic nodes whose attributes may be modified by the
        post-processing go through it. """
        view = self.env['ir.ui.view'].create({'name': 'test', 'type': 'qweb', 'arch': """<t t-name="test">
            <div t-att-class="'a'" t-att-data-src="'/a'"/>
            <span t-attf-style="color: {{ 'red' }}"/>
            <form t-att-action="'/a'"/>
            <img t-att-alt="'a'"/>
            <div t-attf-style="background-image: url({{ '/a' }})"/>
            <div t-attf-class="{{ 'x' }} s_map"/>
            <link t-att-data-href="'/a'"/>
        </t>"""})
        IrQweb = self.registry['ir.qweb']
        with patch.object(IrQweb, '_post_processing_att', autospec=True, side_effect=IrQweb._post_processing_att) as post_processing, \
                MockRequest(self.env, website=self.website) as request:
            html = str(request.env['ir.qweb']._render(view.id))
        self.assertEqual(
            [call.args[1] for call in post_processing.call_args_list], ['form', 'img', 'div', 'div', 'link'],
            "URLs, images, background images and iframe containers are post-processed",
        )
        self.assertIn('<div class="a" data-src="/a"></div>', html)
        self.assertIn('<form action="http://test.cdn/a"></form>', html)
        self.assertIn('<img alt="a" loading="lazy"/>', html)
        self.assertIn('url(http://test.cdn/a)', html)


@tagged('-at_install', 'post_install')
class TestQwebDataSnippet(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.ui.view'].create({
            'name': 'some_html',
            'type': 'qweb',
            'key': 'website.some_html',
            'arch': '''
                <t t-name="some_html">
                    <article>
                        <span>Hello</span>
                        <t t-out="0"/>
                    </article>
                </t>
            '''
        })

        cls.env['ir.ui.view'].create({
            'name': 's_a',
            'type': 'qweb',
            'key': 'website.s_a',
            'arch': '''
                <t t-name="s_a">
                    <section class="hello">
                        <t t-call="website.some_html"/>
                        <t t-out="0"/>
                    </section>
                </t>
            '''
        })
        cls.env['ir.ui.view'].create({
            'name': 's_b',
            'type': 'qweb',
            'key': 'website.s_b',
            'arch': '''
                <t t-name="s_b">
                    <section class="foo">
                        <t t-snippet-call="website.s_a"/>
                    </section>
                </t>
            '''
        })
        cls.env['ir.ui.view'].create({
            'name': 's_c',
            'type': 'qweb',
            'key': 'website.s_c',
            'arch': '''
                <t t-name="s_c">
                    <t t-call="website.some_html">
                        <p>World!</p>
                    </t>
                </t>
            '''
        })
        cls.env['ir.ui.view'].create({
            'name': 's_d',
            'type': 'qweb',
            'key': 'website.s_d',
            'arch_db': '''
                <t t-name="s_d">
                    <t t-snippet-call="website.s_a">
                        <p>World!</p>
                    </t>
                </t>
            '''
        })

    def _normalize_xml(self, html):
        return "\n".join(
            line.strip() for line in html.strip().splitlines() if line.strip()
    )

    def _render_snippet(self, snippet):
        render_template = self.env['ir.ui.view'].create({
            'name': f't-snippet-call_{snippet}',
            'type': 'qweb',
            'arch': f'''
                <t t-snippet-call="{snippet}"/>
            '''
        })
        return self.env['ir.qweb']._render(render_template.id)

    def test_t_call_inside_snippet(self):
        expected_output = '''
            <section class="hello" data-snippet="s_a">
                <article>
                    <span>Hello</span>
                </article>
            </section>
        '''
        rendered = self._render_snippet('website.s_a')
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

    def test_t_snippet_call_inside_snippet(self):
        expected_output = '''
            <section class="foo" data-snippet="s_b">
                <section class="hello" data-snippet="s_a">
                    <article>
                        <span>Hello</span>
                    </article>
                </section>
            </section>
        '''
        rendered = self._render_snippet('website.s_b')
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

    def test_t_call_as_snippet_root(self):
        expected_output = '''
            <article data-snippet="s_c">
                <span>Hello</span>
                <p>World!</p>
            </article>
        '''
        rendered = self._render_snippet('website.s_c')
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

        # test that they are no wrong information in cache
        rendered = self._render_snippet('website.s_c')
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

    def test_t_snippet_call_root_unalter_cache(self):
        noise = self.env['ir.ui.view'].create({
            'name': 't-snippet-call_website.s_c',
            'type': 'qweb',
            'arch': '''
                <t t-snippet-call="website.s_c"/>
            '''
        })
        template = self.env['ir.ui.view'].create({
            'name': 't-snippet-call_website.s_b',
            'type': 'qweb',
            'arch': '''
                <t t-snippet-call="website.s_b"/>
            '''
        })

        expected_output = '''
            <section class="foo" data-snippet="s_b">
                <section class="hello" data-snippet="s_a">
                    <article>
                        <span>Hello</span>
                    </article>
                </section>
            </section>
        '''
        self.env['ir.qweb']._render(noise.id)
        rendered = self.env['ir.qweb']._render(template.id)
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

    def test_t_snippet_call_as_snippet_root(self):
        expected_output = '''
            <section class="hello" data-snippet="s_a">
                <article>
                    <span>Hello</span>
                </article>
                <p>World!</p>
            </section>
        '''
        rendered = self._render_snippet('website.s_d')
        self.assertEqual(self._normalize_xml(rendered), self._normalize_xml(expected_output))

    def test_call_query_count_snippets_template(self):
        actual_queries = []
        with contextmanager(lambda: self._patchExecute(actual_queries))():
            with MockRequest(self.env, website=self.env.ref('base.default_website')) as request:
                render = request.env['ir.ui.view'].render_public_asset('website.snippets')
                self.assertTrue('name="Blockquote"' in render)

        re_sql = re.compile(r'\bir_ui_view\b', re.IGNORECASE)
        ir_ui_view_queries = [q for q in actual_queries if re_sql.search(q)]

        # nb_snippets = 156
        first_search = 1  # for key & website
        t_call_snippets = 2  # number of nested t-calls (t-call > view > t-call > other views...)

        # website_blog/event/sale add snippets calling s_dynamic_snippet_template
        # with nested preview data t-calls, which adds 2 levels of nesting.
        installed_modules = self.env['ir.module.module']._installed()
        if any(
            module in installed_modules
            for module in ('website_blog', 'website_event', 'website_sale')
        ):
            t_call_snippets += 2
        fetch_snippets = 0  # number of fetches (normally performed with the previous search)
        get_root_view = 1  # determine the root views
        # website_sale adds one more root view.
        if 'website_sale' in installed_modules:
            get_root_view += 1
        combine_views = 3  # Queries performed to execute the read combine

        all_ir_ui_view_queries = first_search + t_call_snippets + fetch_snippets + get_root_view + combine_views
        self.assertEqual(len(ir_ui_view_queries), all_ir_ui_view_queries, f'ir_ui_view queries: {all_ir_ui_view_queries}')

        re_sql = re.compile(r'\bwebsite\b', re.IGNORECASE)
        website_queries = [q for q in actual_queries if re_sql.search(q)]
        str_queries = "\n".join(website_queries)

        self.assertLessEqual(len(website_queries), 20, f'Maximum queries: {20}\n{str_queries}')
