# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import odoo
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from unittest.mock import patch
from werkzeug.urls import url_parse

from odoo.addons.website.tests.common import set_url_code


@tagged('-at_install', 'post_install')
class TestRedirect(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_url_code(cls.env.ref('base.lang_fr'))

    def setUp(self):
        super(TestRedirect, self).setUp()

        self.user_portal = self.env['res.users'].with_context({'no_reset_password': True}).create({
            'name': 'Test Website Portal User',
            'login': 'portal_user',
            'password': 'portal_user',
            'email': 'portal_user@mail.com',
            'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])]
        })

    def test_01_redirect_308_model_converter(self):

        self.env['website.rewrite'].create({
            'name': 'Test Website Redirect',
            'redirect_type': '308',
            'url_from': '/test_website/country/<model("res.country"):country>',
            'url_to': '/redirected/country/<model("res.country"):country>',
        })
        country_ad = self.env.ref('base.ad')

        """ Ensure 308 redirect with model converter works fine, including:
                - Correct & working redirect as public user
                - Correct & working redirect as logged in user
                - Correct replace of url_for() URLs in DOM
        """
        url = '/test_website/country/' + self.env['ir.http']._slug(country_ad)
        redirect_url = url.replace('test_website', 'redirected')

        # [Public User] Open the original url and check redirect OK
        r = self.url_open(url)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.url.endswith(redirect_url), "Ensure URL got redirected")
        self.assertTrue(country_ad.name in r.text, "Ensure the controller returned the expected value")
        self.assertTrue(redirect_url in r.text, "Ensure the url_for has replaced the href URL in the DOM")

        # [Logged In User] Open the original url and check redirect OK
        self.authenticate("portal_user", "portal_user")
        r = self.url_open(url)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.url.endswith(redirect_url), "Ensure URL got redirected (2)")
        self.assertTrue('Logged In' in r.text, "Ensure logged in")
        self.assertTrue(country_ad.name in r.text, "Ensure the controller returned the expected value (2)")
        self.assertTrue(redirect_url in r.text, "Ensure the url_for has replaced the href URL in the DOM")

    def test_redirect_308_by_method_url_rewrite(self):
        self.env['website.rewrite'].create([{
            'name': 'Test Website Redirect',
            'redirect_type': '308',
            'url_from': url_from,
            'url_to': f'{url_from}_new',
        } for url_from in ('/get', '/post', '/get_post')])

        self.env.ref('test_website.test_view').arch = '''
            <t>
                <a href="/get"></a><a href="/post"></a><a href="/get_post"></a>
            </t>
        '''

        # [Public User] Open the /test_view url and ensure urls are rewritten
        r = self.url_open('/test_view')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            r.content.strip(),
            b'<a href="/get_new"></a><a href="/post_new"></a><a href="/get_post_new"></a>'
        )

    @mute_logger('odoo.http')  # mute 403 warning
    def test_02_redirect_308_RequestUID(self):
        self.env['website.rewrite'].create({
            'name': 'Test Website Redirect',
            'redirect_type': '308',
            'url_from': '/test_website/200/<model("test.model"):rec>',
            'url_to': '/test_website/308/<model("test.model"):rec>',
        })

        rec_published = self.env['test.model'].create({'name': 'name', 'website_published': True})
        rec_unpublished = self.env['test.model'].create({'name': 'name', 'website_published': False})

        WebsiteHttp = odoo.addons.website.models.ir_http.IrHttp

        def _get_error_html(self, code, value):
            return str(code).split('_')[-1], f"CUSTOM {code}"

        with patch.object(WebsiteHttp, '_get_error_html', _get_error_html):
            # Patch will avoid to display real 404 page and regenerate assets each time and unlink old one.
            # And it allow to be sur that exception id handled by handle_exception and return a "managed error" page.

            # published
            resp = self.url_open(f"/test_website/200/name-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/name-{rec_published.id}")

            resp = self.url_open(f"/test_website/308/name-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 200)

            resp = self.url_open(f"/test_website/200/xx-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/xx-{rec_published.id}")

            resp = self.url_open(f"/test_website/308/xx-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 301)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/name-{rec_published.id}")

            resp = self.url_open(f"/test_website/200/xx-{rec_published.id}", allow_redirects=True)
            self.assertEqual(resp.status_code, 200)
            self.assertURLEqual(resp.url, f"/test_website/308/name-{rec_published.id}")

            # unexisting
            resp = self.url_open("/test_website/200/name-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), "/test_website/308/name-100")

            resp = self.url_open("/test_website/308/name-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

            resp = self.url_open("/test_website/200/xx-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), "/test_website/308/xx-100")

            resp = self.url_open("/test_website/308/xx-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

            # unpublish
            resp = self.url_open(f"/test_website/200/name-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/name-{rec_unpublished.id}")

            resp = self.url_open(f"/test_website/308/name-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

            resp = self.url_open(f"/test_website/200/xx-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/xx-{rec_unpublished.id}")

            resp = self.url_open(f"/test_website/308/xx-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

            # with seo_name as slug
            rec_published.seo_name = "seo_name"
            rec_unpublished.seo_name = "seo_name"

            resp = self.url_open(f"/test_website/200/seo-name-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/seo-name-{rec_published.id}")

            resp = self.url_open(f"/test_website/308/seo-name-{rec_published.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 200)

            resp = self.url_open(f"/test_website/200/xx-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), f"/test_website/308/xx-{rec_unpublished.id}")

            resp = self.url_open(f"/test_website/308/xx-{rec_unpublished.id}", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

            resp = self.url_open("/test_website/200/xx-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 308)
            self.assertURLEqual(resp.headers.get('Location'), "/test_website/308/xx-100")

            resp = self.url_open("/test_website/308/xx-100", allow_redirects=False)
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(resp.text, "CUSTOM 404")

    def test_03_redirect_308_qs(self):
        self.env['website.rewrite'].create({
            'name': 'Test QS Redirect',
            'redirect_type': '308',
            'url_from': '/empty_controller_test',
            'url_to': '/empty_controller_test_redirected',
        })
        r = self.url_open('/test_website/test_redirect_view_qs?a=a')
        self.assertEqual(r.status_code, 200)
        self.assertIn(
            'href="/empty_controller_test_redirected?a=a"', r.text,
            "Redirection should have been applied, and query string should not have been duplicated.",
        )

    @mute_logger('odoo.http')  # mute 403 warning
    def test_04_redirect_301_route_unpublished_record(self):
        # 1. Accessing published record: Normal case, expecting 200
        rec1 = self.env['test.model'].create({
            'name': '301 test record',
            'is_published': True,
        })
        url_rec1 = '/test_website/200/' + self.env['ir.http']._slug(rec1)
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 200)

        # 2. Accessing unpublished record: expecting 404 for public users
        rec1.is_published = False
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        # 3. Accessing unpublished record with redirect to a 404: expecting 404
        redirect = self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect route unpublished record',
            'redirect_type': '301',
            'url_from': url_rec1,
            'url_to': '/404',
        })
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        # 4. Accessing unpublished record with redirect to another published
        # record: expecting redirect to that record
        rec2 = rec1.copy({'is_published': True})
        url_rec2 = '/test_website/200/' + self.env['ir.http']._slug(rec2)
        redirect.url_to = url_rec2
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(
            r.url.endswith(url_rec2),
            "Unpublished record should redirect to published record set in redirect")

    @mute_logger('odoo.http')
    def test_05_redirect_404_notfound_record(self):
        # 1. Accessing unexisting record: raise 404
        url_rec1 = '/test_website/200/unexisting-100000'
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        # 2. Accessing unexisting/unpublished record with redirect to a new url: expecting 301
        redirect = self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect route unexisting record',
            'redirect_type': '301',
            'url_from': url_rec1,
            'url_to': '/get',
        })
        r = self.url_open(url_rec1, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), redirect.url_to)

        r = self.url_open(url_rec1, allow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, redirect.url_to)

    @mute_logger('odoo.http')
    def test_06_redirect_404_unslug_record(self):
        # 1. Accessing nonexisting record: raise 404
        url_rec1 = '/test_website/200/an-old-slug-100000'
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        redirect = self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect route nonexisting record',
            'redirect_type': '301',
            'url_from': '/test_website/200/100000',
            'url_to': '/get',
        })

        # 2. Accessing nonexisting record (without exact slug matching) with redirect to a new url: expecting 301
        r = self.url_open(url_rec1, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), redirect.url_to)

        r = self.url_open(url_rec1, allow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, redirect.url_to)

    @mute_logger('odoo.http')
    def test_07_redirect_404_unslug2slug_record(self):
        rec_unpublished = self.env['test.model'].create({'name': 'name-unpub', 'website_published': False})
        rec_published = self.env['test.model'].create({'name': 'name-pub', 'website_published': True})

        # 1. Accessing nonexisting record: raise 404
        url_rec1 = '/test_website/200/a-random-slug-%d' % rec_unpublished.id
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        self.env['website.rewrite'].create({
            'name': 'Test Website Redirect',
            'redirect_type': '301',
            'url_from': '/test_website/200/%d' % rec_unpublished.id,
            'url_to': '/test_website/200/%d' % rec_published.id,
        })

        # 2. Accessing nonexisting record (without exact slug matching) with redirect to an unslugified url:
        # expecting 301 to slugified record. E.g. /shop/1 => /shop/2 ==> /shop/old-prod-1 -> /shop/new-prod-2
        r = self.url_open(url_rec1, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), '/test_website/200/name-pub-%d' % rec_published.id)

        r = self.url_open(url_rec1, allow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, '/test_website/200/name-pub-%d' % rec_published.id)

    @mute_logger('odoo.http')
    def test_08_redirect_404_unslug_translated_record(self):
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.env['website'].search([]).language_ids = self.env.ref('base.lang_en') + lang_fr
        rec_unpublished = self.env['test.model'].create({'name': 'name-unpub', 'website_published': False})
        rec_published = self.env['test.model'].create({'name': 'name-pub', 'website_published': True})
        rec_published.with_context(lang='fr_FR').name = 'nom-publié'

        # 1. Accessing nonexisting record: raise 404
        url_rec1 = '/test_website/200/another-random-slug-%d' % rec_unpublished.id
        # The prefix may be 'fr' or 'fr_FR' depending on whether another version
        # of French has already been installed.
        fr_prefix = '/' + lang_fr.url_code
        r = self.url_open(url_rec1)
        self.assertEqual(r.status_code, 404)

        self.env['website.rewrite'].create({
            'name': 'Test Website Redirect',
            'redirect_type': '301',
            'url_from': '/test_website/200/%d' % rec_unpublished.id,
            'url_to': '/test_website/200/%d' % rec_published.id,
        })

        # 2. Accessing nonexisting record (without exact slug matching) with redirect to an unslugified url:
        # expecting 301 to slugified record. E.g. /shop/1 => /shop/2 ==> /shop/old-prod-1 -> /shop/new-prod-2
        r = self.url_open(url_rec1, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), '/test_website/200/name-pub-%d' % rec_published.id)

        # 3. Accessing translated nonexisting record (without exact slug matching) with redirect to an unslugified url:
        # expecting 301 to slugified record. E.g. /shop/1 => /shop/2 ==> /shop/old-prod-1 -> /shop/new-prod-2
        r = self.url_open(fr_prefix + url_rec1, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), fr_prefix + '/test_website/200/nom-publi%%C3%%A9-%d' % rec_published.id)

        r = self.url_open(fr_prefix + url_rec1, allow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, fr_prefix + '/test_website/200/nom-publi%%C3%%A9-%d' % rec_published.id)

    @mute_logger('odoo.http')
    def test_09_redirect_absolute_url(self):
        urlfrom = '/test_website/200/a-new-job-20019'
        r = self.url_open(urlfrom, allow_redirects=True)
        self.assertEqual(r.status_code, 404)

        urlto = 'https://example.com/a-job'
        self.env['website.rewrite'].create({
            'name': 'Test Website Redirect',
            'redirect_type': '301',
            'url_from': urlfrom,
            'url_to': urlto,
        })

        r = self.url_open(urlfrom, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), urlto)

    @mute_logger('odoo.http')
    def test_10_redirect_unslug_multi_segment(self):
        # A single redirect stored in the fully-unslugged form should match a
        # slugged URL that has *several* record segments, e.g. a blog post
        # /blog/<blog>/<post>. Every record segment must be unslugged, not only
        # every other one, otherwise the redirect never matches.
        url_slugged = '/test_website/200/blog-2/post-7'
        r = self.url_open(url_slugged)
        self.assertEqual(r.status_code, 404)

        redirect = self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect multi-segment unslug',
            'redirect_type': '301',
            'url_from': '/test_website/200/2/7',
            'url_to': '/get',
        })

        r = self.url_open(url_slugged, allow_redirects=False)
        self.assertEqual(r.status_code, 301)
        self.assertURLEqual(r.headers.get('Location'), redirect.url_to)

    @mute_logger('odoo.http')
    def test_redirect_308_multiple_url_endpoint(self):
        self.env['website.rewrite'].create({
            'name': 'Test Multi URL 308',
            'redirect_type': '308',
            'url_from': '/test_countries_308',
            'url_to': '/test_countries_308_redirected',
        })
        rec1 = self.env['test.model'].create({
            'name': '301 test record',
            'is_published': True,
        })
        url_rec1 = f"/test_countries_308/{self.env['ir.http']._slug(rec1)}"

        resp = self.url_open("/test_countries_308", allow_redirects=False)
        self.assertEqual(resp.status_code, 308)
        self.assertURLEqual(resp.headers.get('Location'), "/test_countries_308_redirected")

        resp = self.url_open(url_rec1)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.url.endswith(url_rec1))

    def test_redirect_with_qs(self):
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect with qs',
            'redirect_type': '301',
            'url_from': '/foo?bar=1',
            'url_to': '/new-page-01',
        })
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect with qs',
            'redirect_type': '301',
            'url_from': '/foo?bar=2',
            'url_to': '/new-page-10?qux=2',
        })
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect without qs',
            'redirect_type': '301',
            'url_from': '/foo',
            'url_to': '/new-page-11',
        })

        # should match qs first
        resp = self.url_open("/foo?bar=1", allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), "/new-page-01?bar=1")

        # should match qs first
        resp = self.url_open("/foo?bar=2", allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), "/new-page-10?qux=2&bar=2")

        # should match no qs
        resp = self.url_open("/foo?bar=3", allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), "/new-page-11?bar=3")

        resp = self.url_open("/foo", allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), "/new-page-11")

        # we dont support wrong get order
        # purpose is to support simple case like content.asp?id=xx
        resp = self.url_open("/foo?oups=1&bar=2", allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), "/new-page-11?oups=1&bar=2")

    def test_redirect_lang_prefix(self):
        lang_en = self.env.ref('base.lang_en')
        lang_es = self.env['res.lang']._activate_lang('es_ES')
        lang_de = self.env['res.lang']._activate_lang('de_DE')
        websites = self.env['website'].search([])
        websites.language_ids = lang_en + lang_es + lang_de
        websites.default_lang_id = lang_en
        en, es, de = lang_en.url_code, lang_es.url_code, lang_de.url_code

        # Test redirect from explicit default lang to implicit default lang page
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect default lang',
            'redirect_type': '301',
            'url_from': f'/{en}/old-page',
            'url_to': '/contactus',
        })
        resp = self.url_open(f'/{en}/old-page')
        self.assertEqual(resp.status_code, 200)
        self.assertURLEqual(resp.url, '/contactus')

        # Test redirect specificity: redirects specific to the current lang have
        # priority. Other langs use the following redirect
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect any lang',
            'redirect_type': '301',
            'url_from': '/old-page',
            'url_to': '/new-page',
        })
        resp = self.url_open(f'/{en}/old-page')
        self.assertEqual(resp.status_code, 200)
        self.assertURLEqual(resp.url, '/contactus')

        resp = self.url_open(f'/{es}/old-page', allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), '/new-page')

        # Test redirect from non-default explicit lang -> implicit default lang
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect non-default lang',
            'redirect_type': '301',
            'url_from': f'/{es}/old-page',
            'url_to': '/new-page-es',
        })
        resp = self.url_open(f'/{es}/old-page', allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), '/new-page-es')

        # Test redirect from explicit lang -> explicit lang
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect other lang',
            'redirect_type': '301',
            'url_from': f'/{es}/other-page',
            'url_to': f'/{de}/contactus',
        })
        resp = self.url_open(f'/{es}/other-page')
        self.assertEqual(resp.status_code, 200)
        self.assertURLEqual(resp.url, f'/{de}/contactus')

        # Test priority with query strings: lang + qs, lang, generic + qs, generic
        self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect any lang with qs',
            'redirect_type': '301',
            'url_from': '/old-page?id=1',
            'url_to': '/new-page-qs',
        })
        resp = self.url_open(f'/{de}/old-page?id=1', allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), '/new-page-qs?id=1')
        resp = self.url_open(f'/{es}/old-page?id=1', allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), '/new-page-es?id=1')
        resp = self.url_open(f'/{en}/old-page?id=1')
        self.assertURLEqual(resp.url, '/contactus?id=1')

        self.env['website.rewrite'].create([{
            'name': 'Test 301 Redirect default lang with qs',
            'redirect_type': '301',
            'url_from': f'/{en}/old-page?id=1',
            'url_to': '/new-page-en-qs',
        }, {
            'name': 'Test 301 Redirect non-default lang with qs',
            'redirect_type': '301',
            'url_from': f'/{es}/old-page?id=1',
            'url_to': '/new-page-es-qs',
        }])
        resp = self.url_open(f'/{en}/old-page?id=1')
        self.assertURLEqual(resp.url, '/new-page-en-qs?id=1')
        resp = self.url_open(f'/{es}/old-page?id=1', allow_redirects=False)
        self.assertEqual(resp.status_code, 301)
        self.assertURLEqual(resp.headers.get('Location'), '/new-page-es-qs?id=1')

        # Test no redirect loop when the target is the same non-existing page
        rewrite = self.env['website.rewrite'].create({
            'name': 'Test 301 Redirect default lang to itself',
            'redirect_type': '301',
            'url_from': f'/{en}/missing-page',
            'url_to': '/missing-page',
        })
        for url_to in [
            '/missing-page', '/missing-page/', '/missing-page?a=1',
            f'/{en}/missing-page?a=1', '/missing-p%61ge',
        ]:
            with self.subTest(url_to=url_to):
                rewrite.url_to = url_to
                resp = self.url_open(f'/{en}/missing-page')
                self.assertEqual(resp.status_code, 404)
                self.assertURLEqual(resp.url, '/missing-page')


@tagged('-at_install', 'post_install')
class TestRedirectPortal(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.customer = cls.env['res.partner'].create({
            'country_id': cls.env.ref('base.fr').id,
            'email': 'mdelvaux34@example.com',
            'lang': 'en_US',
            'name': 'Mathias Delvaux',
        })
        cls.record_portal = cls.env['test.website.mail.portal'].create({
            'name': 'Test Portal Record',
            'partner_id': cls.customer.id,
            'user_id': cls.user_admin.id,
        })
        for group_name, group_func, group_data in cls.record_portal.sudo()._notify_get_recipients_groups(
            cls.env['mail.message'], False
        ):
            if group_name == 'portal_customer' and group_func(cls.customer):
                cls.record_access_url = group_data['button_access']['url']
                break
        else:
            raise AssertionError('Record access URL not found')
        cls.website = cls.env.ref('base.default_website')
        # Other active variants of the tested languages would change the nearest language
        cls.website.language_ids = cls.env.ref('base.lang_en')

    @mute_logger('odoo.addons.base.models.ir_model')
    def test_customer_access_not_logged_language_redirection(self):
        """Check that the customer is redirected to a page in their language."""
        self._setup_website_customer_lang('en_US')
        res = self.url_open(self.record_access_url)
        self.assertEqual(url_parse(res.url).path, f'/my/website_test_portal/{self.record_portal.id}')

        for lang_code in ('fr_FR', 'es_ES'):
            with self.subTest(lang_code=lang_code):
                lang = self._setup_website_customer_lang(lang_code)
                # Language not enabled in the current website: no redirection to customer language to avoid 404
                self.website.language_ids -= lang
                self.opener.cookies.clear()
                res = self.url_open(self.record_access_url)
                self.assertEqual(url_parse(res.url).path, f'/my/website_test_portal/{self.record_portal.id}')
                # Language enabled in the current website: redirection to customer language
                self.website.language_ids += lang
                self.opener.cookies.clear()
                res = self.url_open(self.record_access_url)
                # Using url_code: it's short/full depending on active lang (e.g. "fr_FR" if fr_BE was active before)
                self.assertEqual(url_parse(res.url).path,
                                 f'/{lang.url_code}/my/website_test_portal/{self.record_portal.id}')

    @mute_logger('odoo.addons.base.models.ir_model')
    def test_customer_access_not_logged_nearest_language_redirection(self):
        """Check redirection to nearest site language if customer's language isn't enabled (fr_BE -> fr_FR)."""
        lang_fr = self._setup_website_customer_lang('fr_FR')
        lang_fr_be = self._setup_website_customer_lang('fr_BE')
        self.website.language_ids -= lang_fr_be
        res = self.url_open(self.record_access_url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(url_parse(res.url).path, f'/{lang_fr.url_code}/my/website_test_portal/{self.record_portal.id}')

    def _setup_website_customer_lang(self, lang_code):
        """ Activate language for the website and set it to the customer. """
        lang = self.env['res.lang']._activate_lang(lang_code)
        self.website.language_ids += lang
        self.customer.lang = lang_code
        return lang
