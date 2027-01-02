# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import PropertyMock, patch

from lxml import html

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.http.session import session_store
from odoo.tests import HttpCase, common, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import TransactionCaseWithUserDemo
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.controllers.main import Website
from odoo.addons.website.tests.common import set_url_code

import werkzeug


@tagged('-at_install', 'post_install')
class TestPage(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        View = cls.env['ir.ui.view']
        Page = cls.env['website.page']
        Menu = cls.env['website.menu']

        cls.base_view = View.create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div>content</div>',
            'key': 'test.base_view',
        })

        cls.extension_view = View.create({
            'name': 'Extension',
            'mode': 'extension',
            'inherit_id': cls.base_view.id,
            'arch': '<div position="inside">, extended content</div>',
            'key': 'test.extension_view',
        })

        cls.page_1 = Page.create({
            'view_id': cls.base_view.id,
            'url': '/page_1',
        })

        cls.page_1_menu = Menu.create({
            'name': 'Page 1 menu',
            'page_id': cls.page_1.id,
            'website_id': cls.env.ref('base.default_website').id,
        })

    def test_copy_page(self):
        website_id = self.ref('base.default_website')
        View = self.env['ir.ui.view'].with_context(website_id=website_id)
        Page = self.env['website.page'].with_context(website_id=website_id)
        Menu = self.env['website.menu'].with_context(website_id=website_id)
        # Specific page
        self.specific_view = View.create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div>Specific View</div>',
            'key': 'test.specific_view',
        })
        self.page_specific = Page.create({
            'view_id': self.specific_view.id,
            'url': '/page_specific',
            'website_id': self.ref('base.default_website'),
        })
        self.page_specific_menu = Menu.create({
            'name': 'Page Specific menu',
            'page_id': self.page_specific.id,
            'website_id': self.ref('base.default_website'),
        })
        total_pages = Page.search_count([])
        total_menus = Menu.search_count([])
        # Copying a specific page should create a new page with an unique URL (suffixed by -X)
        Page.clone_page(self.page_specific.id, clone_menu=True)
        cloned_page = Page.search([('url', '=', '/page_specific-1')])
        cloned_menu = Menu.search([('url', '=', '/page_specific-1')])
        self.assertEqual(len(cloned_page), 1, "A page with an URL /page_specific-1 should've been created")
        self.assertEqual(Page.search_count([]), total_pages + 1, "Should have cloned the page")
        # It should also copy its menu with new url/name/page_id (if the page has a menu)
        self.assertEqual(len(cloned_menu), 1, "A specific page (with a menu) being cloned should have it's menu also cloned")
        self.assertEqual(cloned_menu.page_id, cloned_page, "The new cloned menu and the new cloned page should be linked (m2o)")
        self.assertEqual(Menu.search_count([]), total_menus + 1, "Should have cloned the page menu")
        Page.clone_page(self.page_specific.id, page_name="about-us", clone_menu=True)
        cloned_page_about_us = Page.search([('url', '=', '/about-us')])
        cloned_menu_about_us = Menu.search([('url', '=', '/about-us')])
        self.assertEqual(len(cloned_page_about_us), 1, "A page with an URL /about-us should've been created")
        self.assertEqual(len(cloned_menu_about_us), 1, "A specific page (with a menu) being cloned should have it's menu also cloned")
        self.assertEqual(cloned_menu_about_us.page_id, cloned_page_about_us, "The new cloned menu and the new cloned page should be linked (m2o)")
        # It should also copy its menu with new url/name/page_id (if the page has a menu)
        self.assertEqual(Menu.search_count([]), total_menus + 2, "Should have cloned the page menu")

        total_pages = Page.search_count([])
        total_menus = Menu.search_count([])

        # Copying a generic page should create a specific page with same URL
        Page.clone_page(self.page_1.id, clone_menu=True)
        cloned_generic_page = Page.search([('url', '=', '/page_1'), ('id', '!=', self.page_1.id), ('website_id', '!=', False)])
        self.assertEqual(len(cloned_generic_page), 1, "A generic page being cloned should create a specific one for the current website")
        self.assertEqual(cloned_generic_page.url, self.page_1.url, "The URL of the cloned specific page should be the same as the generic page it has been cloned from")
        self.assertEqual(Page.search_count([]), total_pages + 1, "Should have cloned the generic page as a specific page for this website")
        self.assertEqual(Menu.search_count([]), total_menus, "It should not create a new menu as the generic page's menu belong to another website")
        # Except if the URL already exists for this website (its the case now that we already cloned it once)
        Page.clone_page(self.page_1.id, clone_menu=True)
        cloned_generic_page_2 = Page.search([('url', '=', '/page_1-1'), ('id', '!=', self.page_1.id)])
        self.assertEqual(len(cloned_generic_page_2), 1, "A generic page being cloned should create a specific page with a new URL if there is already a specific page with that URL")

    def test_clone_page_edited_in_default_language(self):
        self.env['res.lang']._activate_lang('fr_FR')
        website = self.env.ref('base.default_website')

        self.assertEqual(website.default_lang_id.code, 'en_US')

        view = self.env['ir.ui.view'].create({
            'name': 'Repro View',
            'type': 'qweb',
            'arch': '<div>Original</div>',
            'key': 'test.repro_view',
        })

        view.with_context(lang='fr_FR').arch = '<div>Original FR</div>'
        page = self.env['website.page'].create({
            'view_id': view.id,
            'url': '/repro',
            'website_id': website.id,
        })

        view.with_context(
            lang=website.default_lang_id.code, delay_translations=True,
        ).arch = '<div>Edited</div>'
        view.invalidate_recordset(['arch_db'])
        self.assertEqual(view.with_context(lang='fr_FR').arch, '<div>Original FR</div>',
                         "confirmed fr_FR translation should still be the stale one")
        self.assertEqual(view.with_context(lang='fr_FR', check_translations=True).arch, '<div>Edited</div>',
                         "latest fr_FR content lives in the delayed translation slot")

        dup_url = self.env['website.page'].with_context(lang='fr_FR').clone_page(page.id, clone_menu=False)
        dup = self.env['website.page'].search([('url', '=', dup_url), ('id', '!=', page.id)])
        self.assertEqual(len(dup), 1, "The page should have been duplicated")

        self.assertEqual(
            dup.with_context(lang='fr_FR').arch,
            '<div>Edited</div>',
            "Duplicating an edited page must use its latest (delayed) content, not the stale confirmed translation",
        )

    def test_cow_page(self):
        Menu = self.env['website.menu']
        Page = self.env['website.page']
        View = self.env['ir.ui.view']

        # backend write, no COW
        total_pages = Page.search_count([])
        total_menus = Menu.search_count([])
        total_views = View.search_count([])
        self.page_1.publish_on = '2050-01-01 00:00:00'
        self.page_1.write({'arch': '<div>modified base content</div>'})
        self.assertEqual(total_pages, Page.search_count([]))
        self.assertEqual(total_menus, Menu.search_count([]))
        self.assertEqual(total_views, View.search_count([]))

        # edit through frontend
        self.page_1.with_context(website_id=self.ref('base.default_website')).write({'arch': '<div>website 1 content</div>'})

        # 1. should have created website-specific copies for:
        #    - page
        #    - view x2 (base view + extension view)
        # 2. should not have created menu copy as menus are not shared/COW
        # 3. and shouldn't have touched original records
        self.assertEqual(total_pages + 1, Page.search_count([]))
        self.assertEqual(total_menus, Menu.search_count([]))
        self.assertEqual(total_views + 2, View.search_count([]))

        self.assertEqual(self.page_1.arch, '<div>modified base content</div>')
        self.assertEqual(bool(self.page_1.website_id), False)

        website_id = self.ref('base.default_website')
        new_page = Page.search([('url', '=', '/page_1'), ('id', '!=', self.page_1.id)])
        self.assertEqual(new_page.website_id.id, website_id)
        self.assertEqual(new_page.view_id.inherit_children_ids[0].website_id.id, website_id)
        self.assertEqual(new_page.arch, '<div>website 1 content</div>')
        self.assertEqual(new_page.publish_on, self.page_1.publish_on)

    def test_cow_extension_view(self):
        ''' test cow on extension view itself (like web_editor would do in the frontend) '''
        Menu = self.env['website.menu']
        Page = self.env['website.page']
        View = self.env['ir.ui.view']

        # nothing special should happen when editing through the backend
        total_pages = Page.search_count([])
        total_menus = Menu.search_count([])
        total_views = View.search_count([])
        self.extension_view.write({'arch': '<div>modified extension content</div>'})
        self.assertEqual(self.extension_view.arch, '<div>modified extension content</div>')
        self.assertEqual(total_pages, Page.search_count([]))
        self.assertEqual(total_menus, Menu.search_count([]))
        self.assertEqual(total_views, View.search_count([]))

        # When editing through the frontend a website-specific copy
        # for the extension view should be created. When rendering the
        # original website.page on website 1 it will look differently
        # due to this new extension view.
        self.extension_view.with_context(website_id=self.ref('base.default_website')).write({'arch': '<div>website 1 content</div>'})
        self.assertEqual(total_pages, Page.search_count([]))
        self.assertEqual(total_menus, Menu.search_count([]))
        self.assertEqual(total_views + 1, View.search_count([]))

        self.assertEqual(self.extension_view.arch, '<div>modified extension content</div>')
        self.assertEqual(bool(self.page_1.website_id), False)

        new_view = View.search([('name', '=', 'Extension'), ('website_id', '=', self.ref('base.default_website'))])
        self.assertEqual(new_view.arch, '<div>website 1 content</div>')
        self.assertEqual(new_view.website_id.id, self.ref('base.default_website'))

    def test_cou_page_backend(self):
        Page = self.env['website.page']
        View = self.env['ir.ui.view']

        # currently the view unlink of website.page can't handle views with inherited views
        self.extension_view.unlink()

        self.page_1.unlink()
        self.assertEqual(Page.search_count([('url', '=', '/page_1')]), 0)
        self.assertEqual(View.search_count([('name', 'in', ('Base', 'Extension'))]), 0)

    def test_cou_page_frontend(self):
        Page = self.env['website.page']
        View = self.env['ir.ui.view']
        Website = self.env['website']

        self.env['website'].create({
            'name': 'My Second Website',
        })

        # currently the view unlink of website.page can't handle views with inherited views
        self.extension_view.unlink()

        website_id = self.ref('base.default_website')
        self.page_1.with_context(website_id=website_id).unlink()

        self.assertEqual(bool(self.base_view.exists()), False)
        self.assertEqual(bool(self.page_1.exists()), False)
        # Not COU but deleting a page will delete its menu (cascade)
        self.assertEqual(bool(self.page_1_menu.exists()), False)

        pages = Page.search([('url', '=', '/page_1')])
        self.assertEqual(len(pages), Website.search_count([]) - 1, "A specific page for every website should have been created, except for the one from where we deleted the generic one.")
        self.assertTrue(website_id not in pages.mapped('website_id').ids, "The website from which we deleted the generic page should not have a specific one.")
        self.assertTrue(website_id not in View.search([('name', 'in', ('Base', 'Extension'))]).mapped('website_id').ids, "Same for views")

    def test_open_website_url_default_website(self):
        default_website = self.env.ref('base.default_website')
        default_website.domain = 'https://mysite.odoo.com'
        self.page_1.write({'website_id': default_website.id})
        action = self.page_1.with_context(host_id=default_website.id).open_website_url()
        self.assertNotEqual(action.get('type'), 'ir.actions.act_url',
            "Page on default website should not redirect to real domain")

        other_website = self.env['website'].create({
            'name': 'Other Website',
            'domain': 'https://example.com',
            'sequence': 20,
        })
        self.page_1.write({'website_id': other_website.id})
        action = self.page_1.with_context(host_id=default_website.id).open_website_url()
        self.assertEqual(action.get('type'), 'ir.actions.act_url',
            "Page on non-default website with domain should redirect to real domain")

    def test_copy_password_protected_view(self):
        """ Tests that the duplication of a password-protected view also copies
        the password. Tests that it works for designers, who cannot read the
        password. """
        designer = common.new_test_user(self.env, login='designer', groups='base.group_user,website.group_website_designer')
        View = self.env['ir.ui.view'].with_user(designer)
        protected_view = View.create({
            'name': 'Protected',
            'type': 'qweb',
            'arch': '<div>protected</div>',
            'key': 'test.protected_view',
            'visibility': 'password',
        })
        protected_view.visibility_password_display = 'secret'
        cloned_view = protected_view.copy()
        self.assertTrue(protected_view.sudo().visibility_password)
        self.assertEqual(cloned_view.sudo().visibility_password, protected_view.sudo().visibility_password)

    def test_no_crypt_context_crash_if_password_is_falsy(self):
        """ Tests that _handle_visibility does not crash if a password-protected
        view has a falsy visibility_password. Old databases can contain such
        views, because duplication of a password-protected page did not copy
        the password. """
        View = self.env['ir.ui.view']
        empty_password_view = View.create({
            'name': 'Broken clone',
            'type': 'qweb',
            'arch': '<div>clone</div>',
            'key': 'test.broken_clone_view',
            'visibility': 'password',
        })
        public_user = self.env.ref('base.public_user')
        default_website = self.env.ref('base.default_website')
        with MockRequest(self.env(user=public_user), website=default_website) as mock_request:
            mock_request.params = {'visibility_password': 'secret'}
            self.assertFalse(empty_password_view._handle_visibility(do_raise=False))
            with self.assertRaises(werkzeug.exceptions.Forbidden):
                empty_password_view._handle_visibility(do_raise=True)

    def test_cookies_bar_on_multiple_websites(self):
        websites = self.env.ref('base.default_website') + self.env['website'].create({'name': 'Website 2'})
        domain = [('website_id', 'in', websites.ids), ('url', '=', '/cookie-policy')]
        self.assertFalse(self.env['website.page'].search(domain))

        websites.write({'cookies_bar': True})
        pages = self.env['website.page'].search(domain)
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages.website_id, websites)
        for website in websites:
            self.assertEqual(website.cookie_policy_id.website_id, website)

        websites.write({'cookies_bar': False})
        self.assertFalse(self.env['website.page'].search(domain))
        self.assertFalse(websites.cookie_policy_id)


@tagged('-at_install', 'post_install')
class WithContext(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_url_code(cls.env.ref('base.lang_fr'))

        Page = cls.env['website.page']
        View = cls.env['ir.ui.view']
        cls.base_view = View.create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '''<t name="Homepage" t-name="test.base_view">
                        <t t-call="website.layout">
                            I am a generic page
                        </t>
                    </t>''',
            'key': 'test.base_view',
        })
        cls.page = Page.create({
            'view_id': cls.base_view.id,
            'url': '/page_1',
            'is_published': True,
        })

    def test_unpublished_page(self):
        specific_page = self.page.copy({'website_id': self.env.ref('base.default_website').id})
        specific_page.write({'is_published': False, 'arch': self.page.arch.replace('I am a generic page', 'I am a specific page')})

        self.authenticate(None, None)
        r = self.url_open(specific_page.url)
        self.assertEqual(r.status_code, 404, "Restricted users should see a 404 and not the generic one as we unpublished the specific one")

        self.authenticate('admin', 'admin')
        r = self.url_open(specific_page.url)
        self.assertEqual(r.status_code, 200, "Admin should see the specific unpublished page")
        self.assertEqual('I am a specific page' in r.text, True, "Admin should see the specific unpublished page")

    def test_unpublished_page_deactivated_user(self):
        designer = common.new_test_user(
            self.env,
            login='designer',
            groups='base.group_user,website.group_website_designer',
        )
        self.page.is_published = False

        self.authenticate(designer.login, designer.login)
        r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 200, "Website Designers should see unpublished pages")

        designer.active = False
        r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 404, "Deactivated users should be logged out before serving fallback pages")

    def test_hidden_page_cache_invalidation(self):
        """Ensure that a cached page is not served anymore once it is hidden"""
        self.authenticate(None, None)

        r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 200, "Restricted users should see the published page")

        self.page.write({'is_published': False})
        r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 404, "Restricted users should see a 404 as the page is unpublished")

        self.page.write({'is_published': True})
        r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 200, "Restricted users should see the republished page")

    def test_page_host_indexability(self):
        """Cached HTML must preserve the current host's robots directive."""
        self.env.ref('base.default_website').domain = 'https://example.com'
        self.authenticate(None, None)

        for hosts in [('preview.example.com', 'example.com'), ('example.com', 'preview.example.com')]:
            with self.subTest(hosts=hosts):
                self.env.transaction.invalidate_ormcache()
                # Check indexability on both hosts, regardless of request order.
                for host in hosts:
                    response = self.url_open(self.page.url, headers={'Host': host})
                    self.assertEqual(response.status_code, 200)
                    noindex = html.fromstring(response.content).xpath('//meta[@name="robots"]/@content')
                    self.assertEqual(noindex, ['noindex'] if host == 'preview.example.com' else [], host)

    def test_page_cache_geoip_country(self):
        """Ensure that a page cached for a visitor from one country is not
        served to a visitor from another country."""
        self.authenticate(None, None)

        with patch('odoo.http.geoip.GeoIP.country_code', new_callable=PropertyMock, return_value='BE'):
            r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('"geoip_country_code": "BE"', r.text, "The page should be rendered for a visitor from Belgium")

        with patch('odoo.http.geoip.GeoIP.country_code', new_callable=PropertyMock, return_value='FR'):
            r = self.url_open(self.page.url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('"geoip_country_code": "FR"', r.text, "The page cached for Belgium should not be served to a visitor from France")

    @mute_logger('odoo.addons.rpc.controllers.xmlrpc')
    def test_search(self):
        dbname = common.get_db_name()
        admin_uid = self.env.ref('base.user_admin').id

        pages = self.xmlrpc_object.execute(
            dbname, admin_uid, 'admin',
            'website', 'search_pages', [self.ref('base.default_website')], 'page'
        )
        self.assertIn(
            '/page_1',
            [p['loc'] for p in pages],
        )

    @mute_logger('odoo.http')
    def test_03_error_page_debug(self):
        with MockRequest(self.env, website=self.env.ref('base.default_website')):
            self.base_view.arch = self.base_view.arch.replace('I am a generic page', '<t t-out="15/0"/>')

            # first call, no debug, traceback should not be visible
            r = self.url_open(self.page.url)
            self.assertEqual(r.status_code, 500, "15/0 raise a 500 error page")
            self.assertNotIn('ZeroDivisionError: division by zero', r.text, "Error should not be shown when not in debug.")

            # second call, enable debug, traceback should be visible
            r = self.url_open(self.page.url + '?debug=1')
            self.assertEqual(r.status_code, 500, "15/0 raise a 500 error page (2)")
            self.assertIn('ZeroDivisionError: division by zero', r.text, "Error should be shown in debug.")

            # third call, no explicit debug but it should be enabled by
            # the session, traceback should be visible
            r = self.url_open(self.page.url)
            self.assertEqual(r.status_code, 500, "15/0 raise a 500 error page (2)")
            self.assertIn('ZeroDivisionError: division by zero', r.text, "Error should be shown in debug.")

    def test_04_visitor_no_session(self):
        with patch.object(session_store(), 'save') as session_save,\
             MockRequest(self.env, website=self.env.ref('base.default_website')):
            # no session should be saved for website visitor
            self.url_open(self.page.url).raise_for_status()
            session_save.assert_not_called()

    def test_05_homepage_not_slash_url(self):
        website = self.env.ref('base.default_website')
        # Set another page (/page_1) as homepage
        website.write({
            'homepage_url': self.page.url,
            'domain': self.base_url(),
        })
        assert self.page.url != '/'

        r = self.url_open('/')
        r.raise_for_status()
        self.assertEqual(r.status_code, 200,
                         "There should be no crash when a public user is accessing `/` which is rerouting to another page with a different URL.")
        root_html = html.fromstring(r.content)
        canonical_url = root_html.xpath('//link[@rel="canonical"]')[0].attrib['href']
        self.assertIn(canonical_url, [f"{website.domain}/", f"{website.domain}/page_1"])
        self.assertEqual(root_html.xpath('//head/meta[@property="og:url"]/@content'), [canonical_url])

    def test_opengraph_image_with_absolute_url(self):
        base_url = self.base_url()
        with MockRequest(self.env, website=self.env.ref('base.default_website')):
            self.page.website_meta_og_img = 'http://wrong.example.com/favicon.ico'
            r = self.url_open(self.page.url)
            self.assertEqual(r.status_code, 200)
            self.assertIn(f'"og:image" content="{base_url}/favicon.ico"', r.text)

            self.page.website_meta_og_img = '/logo'
            r = self.url_open(self.page.url)
            self.assertEqual(r.status_code, 200)
            self.assertIn(f'"og:image" content="{base_url}/logo"', r.text)

    def test_website_homepage_url_change(self):
        website = self.env.ref('base.default_website')
        self.assertFalse(website.homepage_url)

        test_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'HomepageUrlTest',
            'type': 'qweb',
            'arch': '<div>HomepageUrlTest</div>',
            'key': 'test.homepage_url_test',
            'url': '/homepage_url_test',
            'is_published': True,
            'website_id': website.id
        })
        self.assertURLEqual(test_page.url, '/homepage_url_test')

        # If one has set the `homepage_url` to a specific page URL..
        website.write({
            'name': 'Test Website',
            'domain': self.base_url(),
            'homepage_url': test_page.url,
        })
        home_url_full = website.domain + '/'
        r = self.url_open('/')
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(b"HomepageUrlTest", r.content)

        # .. and then change that page URL ..
        with MockRequest(self.env, website=website):
            test_page.url = '/url-changed'

        # .. the `homepage_url` should be changed to follow the new page URL
        self.assertEqual(website.homepage_url, '/url-changed')
        r = self.url_open('/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            r.url, home_url_full, """URL should still be '/', note that if this
            `assert` fail, the loaded URL will probably be the first available
            menu different from '/', see homepage controller.""")
        self.assertIn(b"HomepageUrlTest", r.content)

        # Side test: ensure `slugify` and `get_unique_path` changes are
        # correctly replicated in the synced website homepage_url
        with MockRequest(self.env, website=website):
            # `/url-changed_two` will become `/url-changed-two`
            test_page.url = '/url-changed_two'
        self.assertEqual(website.homepage_url, '/url-changed-two')
        r = self.url_open('/')
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(b"HomepageUrlTest", r.content)

    def test_06_homepage_url(self):
        # Setup
        website = self.env.ref('base.default_website')
        website.write({
            'name': 'Test Website',
            'domain': self.base_url(),
            'homepage_url': False,
        })
        contactus_url = '/contactus'
        contactus_url_full = website.domain + contactus_url
        contactus_content = b'content="Contact Us | Test Website"'
        contactus_menu = self.env['website.menu'].create({
            'name': "Contact us",
            'url': contactus_url,
            'website_id': website.id,
            'parent_id': website.menu_id.id,
        })
        home_url = '/'
        home_url_full = website.domain + home_url
        home_content = b'content="Home | Test Website"'
        home_menu = self.env['website.menu'].search([
            ('website_id', '=', website.id),
            ('url', '=', home_url),
        ], limit=1)

        # Case 1: Default case
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #    yes        |     /       |     None
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(home_content, r.content)

        # Case 2: Another page as homepage
        website.homepage_url = contactus_url
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #    yes        |     /       |  /contactus
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(contactus_content, r.content)

        # Case 3: Check we don't fallback on first menu if there is a / page
        contactus_menu.sequence = 2
        website.homepage_url = False
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #    yes        | /contactus  |     None
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(home_content, r.content)

        # Case 6: Wrong URL should fallback on first non "/" menu
        website.homepage_url = '/unexisting'
        home_menu.sequence = 1
        self.assertEqual(website.menu_id.child_id[0], home_menu)
        self.assertEqual(website.menu_id.child_id[1], contactus_menu)
        # ----------------------------------------------------------
        # / page exists | first menu  | second menu  |  homepage_url
        # ----------------------------------------------------------
        #     no        | /           |  /contactus  | /unexisting
        # ----------------------------------------------------------
        r = self.url_open(website.homepage_url)
        self.assertEqual(r.status_code, 404, "The website homepage_url should be a 404")
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, contactus_url_full, "Menu fallback should be a redirect, not a reroute")
        self.assertIn(contactus_content, r.content)

        # Case 4: Check first menu fallback is a redirect (and not a reroute)
        self.env['website.page'].search([('url', '=', home_url)]).unlink()  # this also deletes the / home menu
        website.homepage_url = False
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #     no        | /contactus  |     None
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.history[0].status_code, 303)
        self.assertURLEqual(r.url, contactus_url_full)
        self.assertIn(contactus_content, r.content)

        # Case 5: Check controller redirect and make sure it is a reroute
        website.homepage_url = '/website/info'
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #     no        | /contactus  | /website/info
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertURLEqual(r.url, home_url_full)
        self.assertIn(b'o_website_info', r.content)

        # Case 6: Check controller redirect which has different `auth` method
        website.homepage_url = '/my'
        # -------------------------------------------
        # / page exists | first menu  |  homepage_url
        # -------------------------------------------
        #     no        | /contactus  | /my
        # -------------------------------------------
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(b'<title>My Portal', r.content)
        self.assertIn(b'<title>Contact Us', r.content)
        self.assertURLEqual(r.url, contactus_url_full)
        self.assertEqual(r.history[0].status_code, 303)
        # Now with /contactus which is a public content
        self.env['website.menu'].create({
            'name': '/my first menu',
            'website_id': website.id,
            'parent_id': website.menu_id.id,
            'url': '/my',
            'sequence': 1,
        })
        r = self.url_open(home_url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(b'<title>My Portal', r.content)
        self.assertIn(b'<title>Login', r.content)
        self.assertIn('/web/login?redirect', r.url)
        self.assertEqual(r.history[0].status_code, 303)

    def test_07_alternatives(self):
        website = self.env.ref('base.default_website')
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        website.language_ids = self.env.ref('base.lang_en') + lang_fr
        website.default_lang_id = self.env.ref('base.lang_en')

        with self.subTest(url='/page_1'):
            res = self.url_open('/page_1')
            res.raise_for_status()

            root_html = html.fromstring(res.content)
            canonical_url = root_html.xpath('//link[@rel="canonical"]')[0].attrib['href']
            alternate_en_url = root_html.xpath('//link[@rel="alternate"][@hreflang="en"]')[0].attrib['href']
            alternate_fr_url = root_html.xpath('//link[@rel="alternate"][@hreflang="fr"]')[0].attrib['href']

            self.assertEqual(canonical_url, f'{self.base_url()}/page_1')
            self.assertEqual(alternate_en_url, f'{self.base_url()}/page_1')
            self.assertEqual(alternate_fr_url, f'{self.base_url()}/fr/page_1')

        with self.subTest(url='/fr/page_1'):
            res = self.url_open('/fr/page_1')
            res.raise_for_status()

            root_html = html.fromstring(res.content)
            canonical_url = root_html.xpath('//link[@rel="canonical"]')[0].attrib['href']
            alternate_en_url = root_html.xpath('//link[@rel="alternate"][@hreflang="en"]')[0].attrib['href']
            alternate_fr_url = root_html.xpath('//link[@rel="alternate"][@hreflang="fr"]')[0].attrib['href']

            self.assertEqual(canonical_url, f'{self.base_url()}/fr/page_1')
            self.assertEqual(alternate_en_url, f'{self.base_url()}/page_1')
            self.assertEqual(alternate_fr_url, f'{self.base_url()}/fr/page_1')

    def test_alternate_hreflang(self):
        website = self.env.ref('base.default_website')
        lang_en = self.env.ref('base.lang_en')
        ResLang = self.env['res.lang'].with_context(website_id=website.id)
        lang_fr = ResLang._activate_lang('fr_FR')
        with MockRequest(self.env, website=website):
            # Only one region per lang, the hreflang should be the short code
            website.language_ids = [Command.set((lang_en + lang_fr).ids)]
            langs = ResLang._get_frontend()
            self.assertEqual(langs['en_US']['hreflang'], 'en')
            self.assertEqual(langs['fr_FR']['hreflang'], 'fr')
            # Multiple regions per lang, one lang from the same region should be
            # the short code, others should keep the full code
            lang_be = ResLang._activate_lang('fr_BE')
            lang_ca = ResLang._activate_lang('fr_CA')
            website.language_ids = [Command.set((lang_en + lang_fr + lang_be + lang_ca).ids)]
            langs = ResLang._get_frontend()
            self.assertEqual(langs['en_US']['hreflang'], 'en')
            self.assertEqual(langs['fr_FR']['hreflang'], 'fr-fr')
            self.assertEqual(langs['fr_BE']['hreflang'], 'fr')
            self.assertEqual(langs['fr_CA']['hreflang'], 'fr-ca')
            # Special case for es_419: if there is multiple regions for spanish,
            # including es_419, es_419 should be the one shortened
            lang_es = ResLang._activate_lang('es_ES')
            lang_419 = ResLang._activate_lang('es_419')
            website.language_ids = [Command.set((lang_en + lang_es + lang_419).ids)]
            langs = ResLang._get_frontend()
            self.assertEqual(langs['en_US']['hreflang'], 'en')
            self.assertEqual(langs['es_ES']['hreflang'], 'es-es')
            self.assertEqual(langs['es_419']['hreflang'], 'es')

    def test_07_not_authorized(self):
        # Create page that requires specific user role.
        specific_page = self.page.copy({'website_id': self.ref('base.default_website'), 'url': '/page_2'})
        specific_page.write({
            'arch': self.page.arch.replace('I am a generic page', 'I am a specific page not available for visitors'),
            'is_published': True,
            'visibility': 'restricted_group',
            'group_ids': [Command.link(self.ref('website.group_website_designer'))],
        })
        # Access page as anonymous visitor.
        self.authenticate(None, None)
        r = self.url_open('/page_2')
        # Check that is is rendered as a website page.
        self.assertEqual(403, r.status_code, "Must fail with 403")

        # with the same page url

        specific_page = self.page.copy({'website_id': self.ref('base.default_website'), 'url': '/page_1'})
        specific_page.write({
            'arch': self.page.arch.replace('I am a generic page', 'I am a specific page not available for visitors'),
            'is_published': True,
            'visibility': 'restricted_group',
            'group_ids': [Command.link(self.ref('website.group_website_designer'))],
        })
        # Access page as anonymous visitor.
        self.authenticate(None, None)
        r = self.url_open('/page_1')
        # Check that is is rendered as a website page.
        self.assertEqual(403, r.status_code, "Must fail with 403")
        self.assertTrue('id="wrap"' in r.text, "Must be rendered as a website page")

    def test_page_url_case_insensitive_match(self):
        r = self.url_open('/page_1')
        self.assertEqual(r.status_code, 200, "Reaching page URL, common case")
        r2 = self.url_open('/Page_1', allow_redirects=False)
        self.assertEqual(r2.status_code, 303, "URL exists only in different casing, should redirect to it")
        self.assertURLEqual(r2.headers.get('Location'), '/page_1', "Should redirect /Page_1 to /page_1")

    def test_page_generic_diverged_url(self):
        """ When a generic page is COW and the new COW has its url changed, the
        generic should not be reachable anymore even if the COW page has a
        different URL. Note that they will both still share the same key.
        """
        website_id = self.ref('base.default_website')
        Page = self.env['website.page']
        specific_arch = '<div>website 1 content</div>'
        generic_page = self.page
        generic_page.arch = '<div>content</div>'

        specific_page = Page.search([('url', '=', self.page.url), ('website_id', '=', website_id)])
        self.assertFalse(specific_page, "For this test, the specific page should not exist yet")

        # COW a generic page
        generic_page.view_id.with_context(website_id=self.ref('base.default_website')).save(specific_arch, xpath='/div')
        specific_page = Page.search([('url', '=', self.page.url), ('website_id', '=', website_id)])
        self.assertEqual(specific_page.arch.replace('\n', ''), specific_arch)
        self.assertEqual(generic_page.arch, '<div>content</div>')
        # Change the URL of the specific page
        specific_page.url = '/page_1_specific'
        # Check that the generic page is not reachable anymore
        r = self.url_open(specific_page.url)
        self.assertEqual(r.status_code, 200, "Specific should be reachable")
        r = self.url_open(generic_page.url)
        self.assertEqual(r.status_code, 404, "Generic should not be reachable")

    def test_20_depend_lang(self):
        website = self.env.ref('base.default_website')
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        # lang_fr.write({'url_code': 'fr'})
        website.language_ids = self.env.ref('base.lang_en') + lang_fr
        website.default_lang_id = self.env.ref('base.lang_en')

        self.base_view.arch_db = '''<t name="Homepage" t-name="test.base_view">BIDULE</t>'''
        self.base_view.update_field_translations('arch_db', {
            'en_US': {'BIDULE': 'BIDULE EN !'},
            lang_fr.code: {'BIDULE': 'BIDULE FR !'},
        })

        self.assertEqual(self.env['website.page'].with_context({'lang': 'en_US'}).search([('url', '=', '/page_1')]).arch, '''<t name="Homepage" t-name="test.base_view">BIDULE EN !</t>''')
        self.assertEqual(self.env['website.page'].with_context({'lang': lang_fr.code}).search([('url', '=', '/page_1')]).arch, '''<t name="Homepage" t-name="test.base_view">BIDULE FR !</t>''')

    def test_url_unicity(self):
        website = self.env.ref('base.default_website')
        website.write({
            'name': 'Test Website',
            'domain': self.base_url(),
            'homepage_url': False,
        })

        cafe_url = "/cafe"
        cafe_url_full = website.domain + cafe_url
        test_cafe_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'Cafe',
            'type': 'qweb',
            'arch': '<div>CafeTest</div>',
            'key': 'test.cafe_page_test',
            'url': "/temp_url",
            'is_published': True,
            'website_id': website.id
        })
        # Ensure the url goes through slugify and get_unique_path
        with MockRequest(self.env, website=website):
            test_cafe_page.url = cafe_url
        r1 = self.url_open(cafe_url)
        self.assertEqual(r1.status_code, 200)
        self.assertURLEqual(r1.url, cafe_url_full)

        cafe_with_accent_url = '/café'
        expected_cafe_with_accent_url_full = website.domain + "/café-1"
        test_cafe_with_accent_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'CaféWithAccent',
            'type': 'qweb',
            'arch': '<div>CaféWithAccentTest</div>',
            'key': 'test.cafe_with_accent_page_test',
            'url': "/temp_url",
            'is_published': True,
            'website_id': website.id
        })
        # Ensure the url goes through slugify and get_unique_path
        with MockRequest(self.env, website=website):
            test_cafe_with_accent_page.url = cafe_with_accent_url
        r2 = self.url_open(expected_cafe_with_accent_url_full)
        self.assertEqual(r2.status_code, 200)
        self.assertURLEqual(test_cafe_with_accent_page.url, expected_cafe_with_accent_url_full)

    def test_duplicate_page_created_out_of_order(self):
        website = self.env.ref('base.default_website')
        website.write({
            'name': 'Test Website',
            'domain': self.base_url(),
            'homepage_url': False,
        })

        cafe_one_url = "/cafe-1"
        cafe_one_url_full = website.domain + cafe_one_url
        test_cafe_one_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'Cafe-1',
            'type': 'qweb',
            'arch': '<div>CafeOneTest</div>',
            'key': 'test.cafe_one_page_test',
            'url': "/temp_url",
            'is_published': True,
            'website_id': website.id
        })
        # Ensure the url goes through slugify and get_unique_path
        with MockRequest(self.env, website=website):
            test_cafe_one_page.url = cafe_one_url
        r1 = self.url_open(cafe_one_url)
        self.assertEqual(r1.status_code, 200)
        self.assertURLEqual(r1.url, cafe_one_url_full)

        cafe_url = "/cafe"
        cafe_url_full = website.domain + cafe_url
        test_cafe_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'Cafe',
            'type': 'qweb',
            'arch': '<div>CafeTest</div>',
            'key': 'test.cafe_page_test',
            'url': "/temp_url",
            'is_published': True,
            'website_id': website.id
        })
        # Ensure the url goes through slugify and get_unique_path
        with MockRequest(self.env, website=website):
            test_cafe_page.url = cafe_url
        r2 = self.url_open(cafe_url)
        self.assertEqual(r2.status_code, 200)
        self.assertURLEqual(r2.url, cafe_url_full)

        cafe_with_accent_url = '/café'
        expected_cafe_with_accent_url_full = website.domain + "/café-2"
        test_cafe_with_accent_page = self.env['website.page'].with_context(website_id=website.id).create({
            'name': 'CaféWithAccent',
            'type': 'qweb',
            'arch': '<div>CaféWithAccentTest</div>',
            'key': 'test.cafe_with_accent_page_test',
            'url': "/temp_url",
            'is_published': True,
            'website_id': website.id
        })
        # Ensure the url goes through slugify and get_unique_path
        with MockRequest(self.env, website=website):
            test_cafe_with_accent_page.url = cafe_with_accent_url
        r3 = self.url_open(expected_cafe_with_accent_url_full)
        self.assertEqual(r3.status_code, 200)
        self.assertURLEqual(test_cafe_with_accent_page.url, expected_cafe_with_accent_url_full)


@tagged('-at_install', 'post_install')
class TestPageInMenu(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref('base.default_website')
        cls.page = cls.env['website.page'].create({
            'name': 'In Menu Page',
            'type': 'qweb',
            'arch': '<div>content</div>',
            'key': 'test.in_menu_page',
            'url': '/in-menu-page',
            'website_id': cls.website.id,
        })
        # A menu tree other than the main menu
        other_menu = cls.env['website.menu'].create({
            'name': 'Other Menu',
            'url': '#',
            'website_id': cls.website.id,
        })
        cls.other_entry = cls.env['website.menu'].create({
            'name': 'In Menu Page',
            'url': cls.page.url,
            'page_id': cls.page.id,
            'parent_id': other_menu.id,
            'website_id': cls.website.id,
        })

    def _page_properties(self):
        return self.env['website.page.properties'].create({
            'target_model_id': self.page.id,
            'website_id': self.website.id,
            'url': self.page.url,
        })

    def _main_menu_entries(self):
        return self.env['website.menu'].search([
            ('page_id', '=', self.page.id),
            ('parent_id', '=', self.website.menu_id.id),
        ])

    def test_in_menu_ignores_other_menu_trees(self):
        self.assertFalse(self.page.is_in_menu)
        properties = self._page_properties()
        self.assertFalse(properties.is_in_menu)

        properties.is_in_menu = True
        self.assertEqual(len(self._main_menu_entries()), 1, "Switching 'In Menu' on should add the page to the main menu")
        self.page.invalidate_recordset(['menu_ids', 'is_in_menu'])
        self.assertTrue(self.page.is_in_menu)

        properties = self._page_properties()
        self.assertTrue(properties.is_in_menu)
        properties.is_in_menu = False
        self.assertFalse(self._main_menu_entries(), "Switching 'In Menu' off should remove the page from the main menu")
        self.assertTrue(self.other_entry.exists(), "'In Menu' should not remove the entries of other menu trees")


@tagged('-at_install', 'post_install')
class TestNewPage(common.TransactionCase):
    def test_new_page_used_key(self):
        website = self.env.ref('base.default_website')
        controller = Website()
        with MockRequest(self.env, website=website):
            controller.pagenew(path="snippets")
        pages = self.env['website.page'].search([('url', '=', '/snippets')])
        self.assertEqual(len(pages), 1, "Exactly one page should be at /snippets.")
        self.assertNotEqual(pages.key, "website.snippets", "Page's key cannot be website.snippets.")

    def test_pagenew_links_menu_without_leading_slash(self):
        website = self.env.ref('base.default_website')
        controller = Website()

        menus = self.env['website.menu'].create([
            {
                'name': 'Without space and slash',
                'url': 'foobar',
                'website_id': website.id,
            },
            {
                'name': 'With space and without slash',
                'url': 'bar baz',
                'website_id': website.id,
            },
        ])

        with MockRequest(self.env, website=website):
            for menu in menus:
                controller.pagenew(path=menu.url)

                self.assertTrue(
                    menu.page_id,
                    f"Menu '{menu.name}' was not linked to the created page."
                )


class TestUrlDependencies(TransactionCaseWithUserDemo):
    def test_search_url_dependencies_with_restricted_html_field(self):
        page = self.env['website.page'].create({
            'name': 'Test Page',
            'url': '/test-page',
            'type': 'qweb',
            'arch': '<div>Test</div>',
        })
        # Add a website page into restricted HTML field (here robots_txt) to
        # make sure the page dependency is found in case of field level access
        # rights restriction.
        website = self.env['website'].search([], limit=1)
        website.robots_txt = '''
            <a href="/test-page">Test Page</a>
        '''
        self.env['ir.access'].create([{
            'name': 'read',
            'model_id': self.env['ir.model']._get_id(model),
            'group_id': self.env.ref("base.group_user").id,
            'operation': 'r',
        } for model in ['ir.ui.view', 'website.page']])

        website = website.with_user(self.user_demo)
        with self.assertRaises(AccessError):
            website.robots_txt

        dependencies = website.search_url_dependencies('website.page', page.ids)
        self.assertEqual(
            dependencies['Website'][0]['record_name'],
            website.display_name,
        )

    def test_search_url_dependencies_form_redirect(self):
        website = self.env['website'].search([], limit=1)
        target_page, form_page = self.env['website.page'].create([{
            'name': 'Target Page',
            'url': '/target-page',
            'type': 'qweb',
            'arch': '<div>Target</div>',
            'website_id': website.id,
        }, {
            'name': 'Form Page',
            'url': '/form-page',
            'type': 'qweb',
            'arch': '''
                <form data-success-mode="redirect" data-success-page="/target-page">
                    <button type="submit">Send</button>
                </form>
            ''',
            'website_id': website.id,
        }])
        dependencies = website.search_url_dependencies('website.page', target_page.ids)
        self.assertEqual(
            [dep['record_name'] for dep in dependencies.get('Page', [])],
            [form_page.name],
        )


@tagged('-at_install', 'post_install')
class TestPageBreadcrumbRendering(HttpCase):
    def test_hidden_breadcrumb_rendering(self):
        view = self.env['ir.ui.view'].create({
            'name': 'Breadcrumb child',
            'type': 'qweb',
            'arch': """<t t-name="test.breadcrumb_child">
                        <t t-call="website.layout"><div id="wrap"/></t>
                    </t>""",
            'key': 'test.breadcrumb_child',
        })
        page = self.env['website.page'].create({
            'view_id': view.id,
            'url': '/breadcrumb_child',
            'is_published': True,
            'parent_id': self.env.ref('website.homepage_page').id,
            'breadcrumb_visible': False,
        })

        self.authenticate('admin', 'admin')
        response = self.url_open(page.url)
        response.raise_for_status()
        root = html.fromstring(response.content)

        self.assertTrue(root.xpath("//input[hasclass('o_page_option_data')][@name='breadcrumb_visible']"))
        [breadcrumb] = root.xpath("//div[hasclass('o_page_breadcrumb')]")
        self.assertTrue({'d-none', 'o_snippet_invisible'} <= set(breadcrumb.classes))
        self.assertEqual(breadcrumb.get('data-invisible'), '1')


@tagged('-at_install', 'post_install')
class TestPageHeaderRendering(HttpCase):
    def test_header_footer_page_options_rendering(self):
        view = self.env['ir.ui.view'].create({
            'name': 'Header options page',
            'type': 'qweb',
            'arch': """<t t-name="test.header_options_page">
                        <t t-call="website.layout"><div id="wrap"/></t>
                    </t>""",
            'key': 'test.header_options_page',
        })
        page = self.env['website.page'].create({
            'view_id': view.id,
            'url': '/header_options_page',
            'is_published': True,
            'header_color': 'bg-600',
        })

        # Logged in, so that the page is not served from the cache of public pages.
        self.authenticate('admin', 'admin')

        def get_root():
            response = self.url_open(page.url)
            response.raise_for_status()
            return html.fromstring(response.content)

        [header] = get_root().xpath("//header[@id='top']")
        self.assertIn('bg-600', header.classes)
        self.assertNotIn('d-none', header.classes)

        page.write({'header_visible': False, 'footer_visible': False})
        root = get_root()
        [header] = root.xpath("//header[@id='top']")
        self.assertTrue({'d-none', 'o_snippet_invisible'} <= set(header.classes))
        self.assertEqual(header.get('data-invisible'), '1')
        [footer] = root.xpath("//footer[@id='bottom']")
        self.assertTrue({'d-none', 'o_snippet_invisible'} <= set(footer.classes))
        self.assertEqual(footer.get('data-invisible'), '1')
