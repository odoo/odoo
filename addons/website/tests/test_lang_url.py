# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import lxml.html
from urllib.parse import urlparse

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.tests import HttpCase, tagged


class TestLangUrlCommon(HttpCase):
    def setUp(self):
        super().setUp()

        # Simulate multi lang without loading translations
        self.website = self.env.ref('website.default_website')
        self.lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.lang_fr.write({'url_code': 'fr'})
        self.website.language_ids = self.env.ref('base.lang_en') + self.lang_fr
        self.website.default_lang_id = self.env.ref('base.lang_en')


@tagged('-at_install', 'post_install')
class TestLangUrl(TestLangUrlCommon):
    def test_01_url_lang(self):
        with MockRequest(self.env, website=self.website):
            self.assertEqual(self.env['ir.http']._url_for('', '[lang]'), '/[lang]/mockrequest', "`[lang]` is used to be replaced in the url_return after installing a language, it should not be replaced or removed.")

    def test_02_url_redirect(self):
        url = '/fr_WHATEVER/contactus'
        r = self.url_open(url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, '/fr/contactus', f"fr_WHATEVER should be forwarded to 'fr_FR' lang as closest match, url: {r.url}")

        url = '/fr_FR/contactus'
        r = self.url_open(url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, '/fr/contactus', f"lang in url should use url_code ('fr' in this case), url: {r.url}")

    def test_03_url_cook_lang_not_available(self):
        """ An activated res.lang should not be displayed in the frontend if not a website lang. """
        self.website.language_ids = self.env.ref('base.lang_en')
        r = self.url_open('/fr/contactus')

        if 'lang="en-US"' not in r.text:
            doc = lxml.html.document_fromstring(r.text)
            self.assertEqual(doc.get('lang'), 'en-US', "french should not be displayed as not a frontend lang")

    def test_04_url_cook_lang_not_available(self):
        """ `nearest_lang` should filter out lang not available in frontend.
        Eg: 1. go in backend in english -> request.env.context['lang'] = `en_US`
            2. go in frontend, the request.env.context['lang'] is passed through
               `nearest_lang` which should not return english. More then a
               misbehavior it will crash in website language selector template.
        """
        # 1. Load backend
        self.authenticate('admin', 'admin')
        r = self.url_open('/odoo')
        self.assertEqual(r.status_code, 200)

        for line in r.text.splitlines():
            _, match, session_info_str = line.partition('odoo.__session_info__ = ')
            if match:
                session_info = json.loads(session_info_str[:-1])
                self.assertEqual(session_info['user_context']['lang'], 'en_US', "ensure english was loaded")
                self.assertEqual(session_info['bundle_params']['lang'], 'en_US', "ensure bundle use english")
                break
        else:
            raise ValueError('Session info not found in web page')

        # 2. Remove en_US from frontend
        self.website.language_ids = self.lang_fr
        self.website.default_lang_id = self.lang_fr

        # 3. Ensure visiting /contactus do not crash
        url = '/contactus'
        r = self.url_open(url)
        self.assertEqual(r.status_code, 200)

        if 'lang="fr-FR"' not in r.text:
            doc = lxml.html.document_fromstring(r.text)
            self.assertEqual(doc.get('lang'), 'fr-FR', "Ensure contactus did not soft crash + loaded in correct lang")

        for line in r.text.splitlines():
            _, match, session_info_str = line.partition('odoo.__session_info__ = ')
            if match:
                session_info = json.loads(session_info_str[:-1])
                self.assertEqual(session_info['bundle_params']['lang'], 'fr_FR', "ensure bundle use french")
                break
        else:
            raise ValueError('Session info not found in web page')

    def test_05_invalid_ipv6_url(self):
        view = self.env['ir.ui.view'].create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '<a id="foo" href="http://]">Invalid IP V6</a>',
            'key': 'test.invalid_ipv6_view',
        })

        self.env['website.page'].create({
            'view_id': view.id,
            'url': '/page_invalid_ipv6_url',
            'is_published': True,
        })
        r = self.url_open('/page_invalid_ipv6_url')
        self.assertEqual(r.status_code, 200, 'The page must still load despite the invalid link')
        doc = lxml.html.document_fromstring(r.text)
        [anchor] = doc.xpath('//a[@id="foo"]')
        self.assertEqual(anchor.get('href'), 'http://]', 'The invalid IP URL must be left untouched')

    def test_06_reroute_unicode(self):
        res = self.url_open('/fr/привет')
        self.assertEqual(res.status_code, 404, "Rerouting didn't crash because of unicode path")

        res = self.url_open('/fr/path?привет=1')
        self.assertEqual(res.status_code, 404, "Rerouting didn't crash because of unicode query-string")

    def test_07_nolang_prefix_underscore(self):
        res = self.url_open('/_not_a_lang', allow_redirects=False)
        self.assertEqual(res.status_code, 404, "Should not consider /_not_a_lang as a lang")
        self.assertURLEqual(res.url, '/_not_a_lang', "Should use /_not_a_lang as the path and not a lang")

    def test_08_translation_hash_in_session_info(self):
        """ Once cached, the session info gives the hash of the translations
        served by /website/translations, so the client doesn't need to fetch
        them when its cached version is up to date. On a cold cache, the page
        doesn't compute it: the client gets no hash and fetches them. """
        def get_session_info(url):
            r = self.url_open(url)
            self.assertEqual(r.status_code, 200)
            for line in r.text.splitlines():
                _, match, session_info_str = line.partition('odoo.__session_info__ = ')
                if match:
                    return json.loads(session_info_str[:-1])
            raise ValueError('Session info not found in web page')

        for url, lang in [('/contactus', 'en_US'), ('/fr/contactus', 'fr_FR')]:
            with self.subTest(lang=lang):
                self.env.registry.clear_cache()
                session_info = get_session_info(url)
                self.assertEqual(session_info['bundle_params']['lang'], lang)
                self.assertEqual(session_info['translation_hash'], '')

                r = self.url_open('/website/translations', params={'lang': lang})
                self.assertEqual(get_session_info(url)['translation_hash'], r.json()['hash'])

    def test_09_page_redirect_keeps_lang(self):
        """ A page reached through another url (trailing slash or other case)
        redirects in one hop to its url in the same lang. """
        view = self.env['ir.ui.view'].create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div>Page</div>',
            'key': 'test.page_redirect_lang_view',
        })
        self.env['website.page'].create({
            'view_id': view.id,
            'url': '/page-redirect-lang',
            'is_published': True,
        })
        for url, location in [
            ('/fr/Page-Redirect-Lang?utm_source=newsletter', '/fr/page-redirect-lang?utm_source=newsletter'),
            ('/fr/Page-Redirect-Lang/', '/fr/page-redirect-lang'),
        ]:
            with self.subTest(url=url):
                r = self.url_open(url, allow_redirects=False)
                self.assertEqual(r.status_code, 301)
                self.assertURLEqual(r.headers.get('Location'), location)


@tagged('-at_install', 'post_install')
class TestLangRedirectBots(TestLangUrlCommon):
    HUMAN_UA = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
    BOT_UAS = [
        'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
        'Mozilla/5.0 (compatible; Google-InspectionTool/1.0;)',
        'GoogleOther',
        'meta-externalagent/1.1 (+https://developers.facebook.com/docs/sharing/webmasters/crawler)',
        'meta-webindexer/1.1 (+/documentation/sharing/webmasters/web-crawlers)',
        'Claude-User/1.0; +Claude-User@anthropic.com',
        'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Perplexity-User/1.0; +https://perplexity.ai/perplexity-user)',
        'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot',
    ]

    def assertPageLang(self, response, lang):
        if f'lang="{lang}"' not in response.text:
            doc = lxml.html.document_fromstring(response.text)
            self.assertEqual(doc.get('lang'), lang)

    def test_human_accept_language_redirects(self):
        """ A browser with a preferred language available on the website but
        different from the default one is redirected to that language. """
        r = self.url_open('/contactus', headers={
            'User-Agent': self.HUMAN_UA,
            'Accept-Language': 'fr-FR,fr;q=0.9',
        }, allow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertURLEqual(r.headers.get('Location'), '/fr/contactus')
        self.assertEqual(r.cookies.get('frontend_lang'), 'fr_FR')

    def test_bots_not_redirected_by_accept_language(self):
        """ Crawlers and LLM fetchers now send an Accept-Language header (e.g.
        "en-US,en;q=0.9"). They should never be redirected to another language,
        otherwise they fail to index the default language pages. """
        for user_agent in self.BOT_UAS:
            with self.subTest(user_agent=user_agent):
                self.opener.cookies.clear()  # fresh visitor, no session/lang cookie
                r = self.url_open('/contactus', headers={
                    'User-Agent': user_agent,
                    'Accept-Language': 'fr-FR,fr;q=0.9',
                }, allow_redirects=False)
                self.assertEqual(r.status_code, 200)
                self.assertNotIn('Location', r.headers)
                self.assertPageLang(r, 'en-US')

    def test_bot_can_fetch_alternate_lang_url(self):
        """ Crawlers must still be able to index every language at its own
        URL. """
        r = self.url_open('/fr/contactus', headers={
            'User-Agent': 'Mozilla/5.0 (compatible; Google-InspectionTool/1.0;)',
            'Accept-Language': 'en-US,en;q=0.9',
        }, allow_redirects=False)
        self.assertEqual(r.status_code, 200)
        self.assertPageLang(r, 'fr-FR')


@tagged('-at_install', 'post_install')
class TestControllerRedirect(TestLangUrlCommon):
    def setUp(self):
        self.page = self.env['website.page'].create({
            'name': 'Test View',
            'type': 'qweb',
            'arch': '''<t t-call="website.layout">Test View Page</t>''',
            'key': 'test.test_view',
            'url': '/page_1',
            'is_published': True,
        })
        super().setUp()

    def test_01_controller_redirect(self):
        """ Trailing slash URLs should be redirected to non-slash URLs (unless
            the controller explicitly specifies a trailing slash in the route).
        """

        def assertUrlRedirect(url, expected_url, msg="", code=301):
            if not msg:
                msg = 'Url <%s> differ from <%s>.' % (url, expected_url)

            r = self.url_open(url, method='HEAD', allow_redirects=False)
            self.assertEqual(r.status_code, code)
            parsed_location = urlparse(r.headers.get('Location', ''))
            parsed_expected_url = urlparse(expected_url)
            self.assertEqual(parsed_location.path, parsed_expected_url.path, msg)
            self.assertEqual(parsed_location.query, parsed_expected_url.query, msg)

        self.authenticate('admin', 'admin')

        # Controllers
        assertUrlRedirect('/my/', '/my', "Check for basic controller.")
        assertUrlRedirect('/my/?a=b', '/my?a=b', "Check for basic controller + URL params.")
        # website.page
        assertUrlRedirect('/page_1/', '/page_1', "Check for website.page.")
        assertUrlRedirect('/page_1/?a=b', '/page_1?a=b', "Check for website.page + URL params.")

        # == Same with language ==
        # Controllers
        assertUrlRedirect('/fr/my/', '/fr/my', "Check for basic controller with language in URL.")
        assertUrlRedirect('/fr/my/?a=b', '/fr/my?a=b', "Check for basic controller with language in URL + URL params.")
        # Homepage (which is a controller)
        assertUrlRedirect('/fr/', '/fr', "Check for homepage + language.")
        assertUrlRedirect('/fr/?a=b', '/fr?a=b', "Check for homepage + language + URL params")
        # website.page
        assertUrlRedirect('/fr/page_1/', '/fr/page_1', "Check for website.page with language in URL.")
        assertUrlRedirect('/fr/page_1/?a=b', '/fr/page_1?a=b', "Check for website.page with language in URL + URL params.")
