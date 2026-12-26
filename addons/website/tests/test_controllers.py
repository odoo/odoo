# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from urllib.parse import parse_qs

import lxml.html
from urllib3.util import parse_url
from werkzeug.test import EnvironBuilder
from werkzeug.urls import url_encode

from odoo import tests
from odoo.tests.common import JsonRpcException, MockHTTPClient
from odoo.tools.misc import mute_logger, submap
from odoo.addons.website.controllers.main import Website
from odoo.addons.website.controllers.backend import WebsiteBackend
from odoo.addons.http_routing.tests.common import MockRequest


@tests.tagged('post_install', '-at_install')
class TestControllers(tests.HttpCase):

    @mute_logger('odoo.addons.http_routing.models.ir_http', 'odoo.http')
    def test_last_created_pages_autocompletion(self):
        self.authenticate("admin", "admin")
        Page = self.env['website.page']
        last_5_url_edited = []
        base_url = self.env['ir.config_parameter'].sudo().get_str('web.base.url')
        suggested_links_url = base_url + '/website/get_suggested_links'

        old_pages = Page
        for i in range(0, 10):
            new_page = Page.create({
                'name': 'Generic',
                'type': 'qweb',
                'arch': '''
                    <div>content</div>
                ''',
                'key': "test.generic_view-%d" % i,
                'url': "/generic-%d" % i,
                'is_published': True,
            })
            if i % 2 == 0:
                old_pages += new_page
            else:
                last_5_url_edited.append(new_page.url)

        self.url_open(url=suggested_links_url, json={'params': {'needle': '/', 'limit': 10}})
        # mark as old
        old_pages._write({'write_date': '2020-01-01'})

        res = self.url_open(url=suggested_links_url, json={'params': {'needle': '/', 'limit': 10}})
        resp = json.loads(res.content)
        assert 'result' in resp
        urls = [o['value'] for o in resp['result']['links']]
        self.assertEqual(set(urls[:5]), set(last_5_url_edited))
        self.assertEqual(len(urls), len(set(urls)), "Each URL is suggested once")

    def test_suggested_links_order_when_typing(self):
        self.authenticate('admin', 'admin')
        for url in ('/contactus-team', '/contactus-form'):
            self.env['website.page'].create({
                'name': 'Contact %s' % url,
                'type': 'qweb',
                'arch': '<div>content</div>',
                'key': 'test.%s' % url[1:],
                'url': url,
                'is_published': True,
            })

        def get_suggested_urls(recent_url=None):
            res = self.make_jsonrpc_request('/website/get_suggested_links', {
                'needle': '/contactus', 'limit': 15, 'recent_url': recent_url,
            })
            return [link['value'] for link in res['links']]

        urls = get_suggested_urls()
        self.assertEqual(urls[0], '/contactus')
        self.assertEqual(urls, sorted(urls, key=lambda url: (len(url), url)))

        # The recently used URL that matches comes before the shortest one.
        urls = get_suggested_urls(recent_url='/contactus-team')
        self.assertEqual(urls[:2], ['/contactus-team', '/contactus'])

    def test_suggested_links_translated(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env.ref('base.default_website').language_ids |= self.env.ref('base.lang_fr')
        self.authenticate('admin', 'admin')
        self.opener.cookies.set('frontend_lang', 'fr_FR')
        res = self.make_jsonrpc_request('/website/get_suggested_links', {'needle': '/fr/contact'})
        self.assertIn('/fr/contactus', [link['value'] for link in res['links']])

    def test_02_client_action_iframe_url(self):
        urls = [
            '/',  # Homepage URL (special case)
            '/contactus',  # Regular website.page URL
            '/website/info',  # Controller (!!also testing multi slashes URL!!)
            '/contactus?name=testing',  # Query string URL
        ]
        for url in urls:
            resp = self.url_open(f'/@{url}')
            self.assertURLEqual(resp.url, url, "Public user should have landed in the frontend")
        self.authenticate("admin", "admin")
        for url in urls:
            resp = self.url_open(f'/@{url}')
            backend_params = url_encode(dict(path=url))
            self.assertURLEqual(
                resp.url, f'/odoo/action-website.website_preview?{backend_params}',
                "Internal user should have landed in the backend")

    def test_03_website_image(self):
        attachment = self.env['ir.attachment'].create({
            'name': 'one_pixel.png',
            'raw': 'iVBORw0KGgoAAAANSUhEUgAAAAYAAAAGCAYAAADgzO9IAAAAJElEQVQI'
                     'mWP4/b/qPzbM8Pt/1X8GBgaEAJTNgFcHXqOQMV4dAMmObXXo1/BqAAAA'
                     'AElFTkSuQmCC',
            'public': True,
        })

        res = self.url_open(f'/website/image/ir.attachment/{attachment.id}_unique/raw?download=1')
        res.raise_for_status()

        headers = {
            'content-length': '93',
            'content-type': 'image/png',
            'content-disposition': 'attachment; filename=one_pixel.png',
            'cache-control': 'public, max-age=31536000, immutable',
        }
        self.assertEqual(submap(res.headers, headers.keys()), headers)
        self.assertEqual(res.content, attachment.raw.content)

    def test_04_website_partner_avatar(self):
        partner = self.env['res.partner'].create({'name': "Jack O'Neill"})

        with self.subTest(published=False):
            partner.website_published = False
            res = self.url_open(f'/website/image/res.partner/{partner.id}/avatar_128?download=1')
            self.assertEqual(res.status_code, 404, "Public user should't access avatar of unpublished partners")

        with self.subTest(published=True):
            partner.website_published = True
            res = self.url_open(f'/website/image/res.partner/{partner.id}/avatar_128?download=1')
            self.assertEqual(res.status_code, 200, "Public user should access avatar of published partners")

        with self.subTest(published=True):
            partner.website_published = True
            self.patch(self.env.registry[partner._name].avatar_128, 'groups', 'base.group_system')
            res = self.url_open(f'/website/image/res.partner/{partner.id}/avatar_128?download=1')
            self.assertEqual(
                res.status_code,
                404,
                "Public user shouldn't access record fields with a `groups` even if published"
            )

    def test_05_seo_suggest_language_regex(self):
        """
        Test the seo_suggest method to verify it properly handles different
        language inputs, sends correct parameters ('hl' for host language and
        'gl' for geolocation) to the Google API, and returns the expected
        suggestions. The test checks a variety of cases including:
        - Regional language codes (e.g., 'en_US', 'fr_FR')
        - Basic language codes (e.g., 'es', 'sr')
        - Language codes with script modifier (e.g., 'sr_RS@latin',
          'zh_CN@pinyin')
        - Empty string input to handle default case
        """
        mock_get = MockHTTPClient(
            method='GET',
            return_body='''<?xml version="1.0"?>
                <toplevel>
                    <CompleteSuggestion>
                        <suggestion data="test suggestion"/>
                    </CompleteSuggestion>
                </toplevel>'''
        )
        # Test cases with different language inputs and expected hl and gl
        # values.
        test_cases = [
            ('en_US', ['en', 'US']),         # US English
            ('fr_FR', ['fr', 'FR']),         # French in France
            ('es', ['es', '']),              # Spanish without country code
            ('sr_RS@latin', ['sr', 'RS']),   # Serbian with script in Serbia
            ('zh_CN@pinyin', ['zh', 'CN']),  # Chinese with pinyin script in China
            ('sr@latin', ['sr', '']),        # Serbian with script but no country
            ('', ['en', 'US'])               # Default case (empty lang. input)
        ]

        for lang_input, expected_output in test_cases:
            # subTest creates an isolated context for each test case, allowing
            # failures to be reported separately.
            with self.subTest(lang=lang_input), mock_get:
                result = Website.seo_suggest(self, keywords="test", lang=lang_input)

                # Extract the parameters that were passed in the mock
                qs = parse_qs(parse_url(mock_get.calls[0].url).query)

                # Verify that the 'hl' parameter (host language) matches the
                # expected output
                self.assertEqual(qs['hl'], [expected_output[0]])

                # Verify that the 'gl' parameter (geolocation) matches the
                # expected output
                self.assertEqual(qs.get('gl', ['']), [expected_output[1]])

                # Verify that the returned result contains the expected
                # suggestion "test suggestion"
                self.assertIn('test suggestion', result)

    def test_06_website_action(self):
        """
        Test the website action controller to ensure it correctly handles
        different action types and returns the expected results.
        """
        self.authenticate("admin", "admin")
        self.env['ir.actions.server'].create({
            'name': 'Test Action',
            'website_published': True,
            'website_path': 'my_test_action',
            'model_id': self.ref('base.model_res_partner'),
            'code': """response = request.make_response("{'message': 'Succeeded'}")""",
            'state': 'code',
            'type': 'ir.actions.server',
        })

        # Test that the action response is correctly returned when accessed
        res = self.url_open('/website/action/my_test_action')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, "{'message': 'Succeeded'}")

    def test_07_get_media_elements(self):
        test_view = self.env["ir.ui.view"].create({
            "name": "Media Template Test View",
            "type": "qweb",
            "arch_db": """
                <template>
                    <div>
                        <img t-att-src="dynamic_source1" />
                        <img t-att-src="dynamic_source2" alt="Dynamic img" />
                        <img t-attf-src="/path/{{variable}}" />
                        <img src="/static/image1.jpg" alt="Static 1" />
                        <img src="/static/image2.jpg" alt="Static 2" role="presentation" />
                        <img src="/static/image3.png" />
                        <img src="/static/image4.png" role="presentation" />
                        <div class="media_iframe_video" data-embed-url="//www.youtube.com/embed/abc">
                            <div class="media_iframe_video_size"></div>
                        </div>
                        <div class="media_iframe_video" data-oe-expression="//player.vimeo.com/video/123" data-video-description="Vimeo"></div>
                    </div>
                </template>
            """,
        })
        models = [{"model": "ir.ui.view", "id": test_view.id, "field": "arch"}]

        with MockRequest(self.env, website=self.env.ref('base.default_website')):
            result = Website().get_media_elements(models)
            parsed_result = json.loads(result)

            expected_media = [
                ("img", "/static/image1.jpg"),
                ("img", "/static/image3.png"),
                ("img", "/static/image4.png"),
                ("video", "//www.youtube.com/embed/abc"),
                ("video", "//player.vimeo.com/video/123"),
            ]
            actual_media = [(media["type"], media["src"]) for media in parsed_result]

            self.assertEqual(
                expected_media,
                actual_media,
                "XPath should filter out dynamic images, include only static images and videos",
            )
            self.assertEqual(
                [media["description"] for media in parsed_result if media["type"] == "video"],
                ["", "Vimeo"],
                "Video descriptions should be read from data-video-description",
            )

    def test_website_force_domain_redirect(self):
        """
        Test that /website/force/{website.id} redirects domain correctly
        """
        self.env.user.group_ids += self.env.ref('website.group_multi_website')
        website = self.env['website'].search([], limit=1)
        website.domain = self.base_url()
        with MockRequest(self.env, website=website, url_root='http://example.com') as mock_request:
            mock_request.httprequest.environ = EnvironBuilder(base_url='http://example.com').get_environ()
            redirect = Website().website_force(website_id=website.id, path='/?a=b&c=d')
            self.assertEqual(
                redirect.headers['Location'],
                f'{self.base_url()}/website/force/{website.id}?isredir=1&path=%2F%3Fa%3Db%26c%3Dd'
            )

    def test_website_fetch_dashboard_data(self):
        """
        Test that /website/fetch_dashboard_data defaults to the base.default_website
        """
        default_website = self.env.ref('base.default_website')
        alternative_website = self.env['website'].create({
            'name': 'Alternative Website',
        })
        with MockRequest(self.env):
            dashboard_data = WebsiteBackend().fetch_dashboard_data(None)
        # dashboard_data should contain at least default and alternative
        # website, and only the default one should be selected
        data_per_website = {
            website["id"]: website
            for website in dashboard_data["websites"]
        }
        default_website_dashboard = data_per_website[default_website.id]
        alternative_website_dashboard = data_per_website[alternative_website.id]
        self.assertTrue(default_website_dashboard.get('selected'))
        self.assertFalse(alternative_website_dashboard.get('selected'))

    def test_llms_txt(self):
        """Verify /llms.txt returns 404 when empty and serves content when configured."""
        website = self.env['website'].search([], limit=1)
        # No content -> return 404
        res = self.url_open('/llms.txt')
        self.assertEqual(res.status_code, 404)

        # Configure llms.txt
        content = "test: adding content to llms.txt"
        website.llms_txt = content

        # Content should now be available
        res = self.url_open('/llms.txt')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.text, content)

    def test_robots_and_meta(self):
        # 1. Check robots.txt content
        res = self.url_open('/robots.txt')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Disallow: /web/login', res.text)
        self.assertIn('Disallow: /web/signup', res.text)
        self.assertIn('Disallow: /web/reset_password', res.text)
        self.assertIn('Disallow: /my/', res.text)

        # 2. Check that the login page does not contain the noindex meta tag
        res_login = self.url_open('/web/login')
        self.assertEqual(res_login.status_code, 200)
        self.assertNotIn('meta name="robots" content="noindex', res_login.text)

    @mute_logger('odoo.addons.http_routing.models.ir_http', 'odoo.http')
    def test_error_page_flag(self):
        tests.new_test_user(self.env, 'internal_user', groups='base.group_user')
        self.env['website.page'].create({
            'name': 'Direct 404',
            'type': 'qweb',
            'key': 'website.test_error_page_flag',
            'arch': '<t t-call="website.page_404"/>',
            'url': '/test-error-page-flag',
            'is_published': True,
        })
        for login, url, status, template_xpath, is_error_page in [
            ("admin", "/", 200, "/html[starts-with(@data-main-object, 'website.page(')]", False),
            # Preview of a system page, from the controller
            ("admin", "/website/http_error/403", 200, "//*[@id='oe_structure_403_layout_1']", True),
            # 404 of a non designer, from the exception handler only
            ("internal_user", "/does-not-exist", 404, "//section[contains(@class, 's_hero_404_ghost')]", True),
            # 404 page rendered directly, from the template only
            ("admin", "/test-error-page-flag", 200, "//section[contains(@class, 's_hero_404_ghost')]", True),
        ]:
            with self.subTest(login=login, url=url):
                self.authenticate(login, login)
                res = self.url_open(url, allow_redirects=False)
                self.assertEqual(res.status_code, status)
                html = lxml.html.fromstring(res.content)
                self.assertTrue(html.xpath(template_xpath))
                self.assertEqual(html.get("data-is-error-page"), "True" if is_error_page else None)

    def _update_broken_links(self, **link):
        admin_env = self.env(user=self.env.ref('base.user_admin'))
        with MockRequest(admin_env, website=self.env.ref('base.default_website')):
            Website().update_broken_links([{
                'res_model': 'ir.ui.view',
                'field': 'arch',
                'remove': False,
                **link,
            }])

    def test_update_broken_links_all_languages(self):
        self.env['res.lang']._activate_lang('fr_FR')
        view = self.env['ir.ui.view'].create({
            'name': 'Broken Link Test View',
            'type': 'qweb',
            'website_id': self.env.ref('base.default_website').id,
            'arch': '<div><a role="menuitem" href="/broken">Link</a></div>',
        })
        view.update_field_translations('arch_db', {'fr_FR': {'Link': 'Lien'}})
        # Edit the default language with a delayed translation in French.
        view.with_context(delay_translations=True).arch = '<div><a role="menuitem" href="/broken">New link</a></div>'
        self.assertIn('_fr_FR', view._get_stored_translations('arch_db'))

        self._update_broken_links(res_id=view.id, oldLink='/broken', newLink='/fixed')

        translations = view._get_stored_translations('arch_db')
        self.assertEqual(set(translations), {'en_US', 'fr_FR', '_fr_FR'})
        for lang, value in translations.items():
            self.assertIn('href="/fixed"', value, f"The link should be fixed in {lang}")
            self.assertNotIn('/broken', value, f"The link should be fixed in {lang}")
        self.assertIn('Lien', view.with_context(lang='fr_FR').arch)
        self.assertIn('New link', view.with_context(lang='fr_FR', check_translations=True).arch)

    def test_update_broken_links_with_anchor(self):
        view = self.env['ir.ui.view'].create({
            'name': 'Broken Link Test View',
            'type': 'qweb',
            'website_id': self.env.ref('base.default_website').id,
            'arch': '<div><a href="/broken#section">Link</a><a href="/broken#other">Other</a></div>',
        })
        # The dialog sends the link without its anchor.
        self._update_broken_links(res_id=view.id, oldLink='/broken', newLink='/fixed')
        self.assertIn('href="/fixed#section"', view.arch)
        self.assertIn('href="/fixed#other"', view.arch)

        # The anchor of the new link replaces the stored one.
        self._update_broken_links(res_id=view.id, oldLink='/fixed', newLink='/new#top')
        self.assertEqual(view.arch.count('href="/new#top"'), 2)


@tests.tagged('post_install', '-at_install')
class TestRenderFieldController(tests.HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Field Partner'})

    def _render_field(self, expression, model='res.partner', res_id=None, default_value=None):
        return self.make_jsonrpc_request('/website/field/render', {
            'model': model,
            'res_id': res_id or self.partner.id,
            'expression': expression,
            'default_value': default_value,
        })

    def test_render_field(self):
        self.authenticate('admin', 'admin')
        field_el = lxml.html.fragment_fromstring(self._render_field('partner.name'))
        self.assertEqual(field_el.tag, 'span')
        self.assertEqual(field_el.text, 'Field Partner')
        self.assertEqual(field_el.get('data-oe-expression'), 'partner.name')
        self.assertEqual(field_el.get('data-oe-render-type'), 'field')
        self.assertEqual(field_el.get('data-oe-model'), 'res.partner')
        self.assertEqual(field_el.get('data-oe-id'), str(self.partner.id))
        self.assertEqual(field_el.get('data-oe-field'), 'name')

    def test_render_field_default_value(self):
        self.authenticate('admin', 'admin')
        default_value = '<b>No</b> comment'
        # empty field: the default value is displayed, as text
        field_el = lxml.html.fragment_fromstring(
            self._render_field('partner.function', default_value=default_value))
        self.assertEqual(field_el.text_content(), default_value)
        self.assertFalse(len(field_el), "The default value is escaped")
        # set field: the value is displayed, the default value is kept
        field_el = lxml.html.fragment_fromstring(
            self._render_field('partner.name', default_value=default_value))
        self.assertEqual(field_el.text, 'Field Partner')
        # the default value is saved in the view as the body of the t-field,
        # and is still displayed as text once the view is rendered
        field_ref = self.env['ir.ui.view'].to_field_ref(field_el)
        self.assertEqual(field_ref.get('t-field'), 'partner.name')
        view = self.env['ir.ui.view'].create({
            'name': 'Field default value',
            'type': 'qweb',
            'arch': f'<t t-name="test">{lxml.etree.tostring(field_ref, encoding="unicode")}</t>',
        })
        rendered = lxml.html.fragment_fromstring(str(
            self.env['ir.qweb']._render(view.id, {'partner': self.env['res.partner'].new()})))
        self.assertEqual(rendered.text_content(), default_value)
        self.assertFalse(len(rendered), "The default value is still escaped")

    @mute_logger('odoo.http')
    def test_render_field_invalid(self):
        self.authenticate('admin', 'admin')
        for expression in (
            'partner',  # no field
            'partner.parent_id.name',  # chained
            '__builtins__.name',
            'partner.__class__',
            'partner.does_not_exist',
        ):
            with self.subTest(expression=expression), self.assertRaises(JsonRpcException):
                self._render_field(expression)
        with self.assertRaises(JsonRpcException):
            self._render_field('partner.name', model='does.not.exist')

    @mute_logger('odoo.http')
    def test_render_field_not_readable_by_visitors(self):
        self.authenticate('admin', 'admin')
        signup_type = self.env['res.partner']._fields['signup_type']
        self.assertTrue(self.partner.has_field_access(signup_type, 'read'))
        with self.assertRaises(JsonRpcException) as e:
            self._render_field('partner.signup_type')
        self.assertEqual(str(e.exception), 'odoo.exceptions.UserError')

    def test_allowed_fields(self):
        self.authenticate('admin', 'admin')
        allowed_fields = self.make_jsonrpc_request('/website/field/allowed_fields', {'model': 'res.partner'})
        self.assertIn('name', allowed_fields)
        self.assertNotIn('signup_type', allowed_fields, "Fields not readable by visitors are excluded")
