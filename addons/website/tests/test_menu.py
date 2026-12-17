import json

from hashlib import sha256
from lxml import html
from unittest.mock import Mock, patch
from werkzeug.urls import url_parse

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.tests import common
from odoo.exceptions import UserError


class TestMenu(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.nb_website = cls.env['website'].search_count([])

    def test_01_menu_not_duplicated(self):
        Menu = self.env['website.menu']
        total_menu_items = Menu.search_count([])

        menu_root = Menu.create({
            'name': 'Root',
        })

        Menu.create({
            'name': 'Child',
            'parent_id': menu_root.id,
        })
        self.assertEqual(total_menu_items + 2, Menu.search_count([]), "Creating template menus should not duplicate them (only importing)")

    def test_menu_visible_password_view_skips_handle_visibility(self):
        """ When a password protected page is accessed, the request contains a
        password. This test ensures that if a menu contains a link to another
        password protected page, the password in the current request is never
        tested against the linked page. """
        View = self.env['ir.ui.view']
        Page = self.env['website.page']
        Menu = self.env['website.menu']

        default_website = self.env.ref('base.default_website')

        view = View.create({
            'name': 'Protected',
            'type': 'qweb',
            'arch': '<div>protected</div>',
            'key': 'test.menu_protected_view',
            'visibility': 'password',
        })
        page = Page.create({
            'view_id': view.id,
            'url': '/menu-protected',
            'is_published': True,
            'website_id': default_website.id,
        })
        menu = Menu.create({
            'name': 'Protected menu',
            'page_id': page.id,
            'website_id': default_website.id,
        })
        public_user = self.env.ref('base.public_user')
        with MockRequest(self.env(user=public_user), website=default_website) as mock_request:
            mock_request.params = {'visibility_password': 'secret'}
            menu_pub = mock_request.env['website.menu'].browse(menu.id)
            with patch.object(self.registry['ir.ui.view'], '_handle_visibility') as mocked_handle_visibility:
                is_visible = menu_pub.is_visible
                mocked_handle_visibility.assert_not_called()
            self.assertTrue(is_visible)

    def test_02_menu_count(self):
        Menu = self.env['website.menu']
        total_menu_items = Menu.search_count([])

        top_menu = self.env.ref('base.default_website').menu_id
        data = [
            {
                'id': 'new-1',
                'parent_id': top_menu.id,
                'name': 'New Menu Specific 1',
                'url': '/new-specific-1',
                'is_mega_menu': False,
            },
            {
                'id': 'new-2',
                'parent_id': top_menu.id,
                'name': 'New Menu Specific 2',
                'url': '/new-specific-2',
                'is_mega_menu': False,
            }
        ]
        Menu.save(self.ref('base.default_website'), {'data': data, 'to_delete': []})

        self.assertEqual(total_menu_items + 2, Menu.search_count([]), "Creating 2 new menus should create only 2 menus records")

    def test_04_specific_menu_translation(self):
        IrModuleModule = self.env['ir.module.module']
        if self.env['website'].search_count([]) == 1:
            self.env['website'].create({
                'name': 'My Website 2',
                'domain': '',
                'sequence': 20,
            })

        Menu = self.env['website.menu']
        existing_menus = Menu.search([])

        default_menu = self.env.ref('website.main_menu')
        template_menu = Menu.create({
            'parent_id': default_menu.id,
            'name': 'Menu in english',
            'url': 'turlututu',
        })
        template_menu._copy_menu_hierarchy()
        new_menus = Menu.search([]) - existing_menus
        specific1, specific2 = new_menus.with_context(lang='fr_FR') - template_menu

        # create fr_FR translation for template menu
        self.env.ref('base.lang_fr').active = True
        template_menu.with_context(lang='fr_FR').name = 'Menu en français'
        self.assertEqual(specific1.name, 'Menu in english',
                         'Translating template menu does not translate specific menu')

        # have different translation for specific website
        specific1.name = 'Menu in french'

        # loading translation add missing specific translation
        IrModuleModule._load_module_terms(['website'], ['fr_FR'])
        Menu.invalidate_model(['name'])
        self.assertEqual(specific1.name, 'Menu in french',
                         'Load translation without overwriting keep existing translation')
        self.assertEqual(specific2.name, 'Menu en français',
                         'Load translation add missing translation from template menu')

        # loading translation with overwrite sync all translations from menu template
        IrModuleModule._load_module_terms(['website'], ['fr_FR'], overwrite=True)
        Menu.invalidate_model(['name'])
        self.assertEqual(specific1.name, 'Menu en français',
                         'Load translation with overwriting update existing menu from template')

    def test_05_default_menu_unlink(self):
        Menu = self.env['website.menu']
        total_menu_items = Menu.search_count([])

        default_menu = self.env.ref('website.main_menu')
        default_menu.child_id[0].unlink()
        self.assertEqual(total_menu_items - 1 - self.nb_website, Menu.search_count([]), "Deleting a default menu item should delete its 'copies' (same URL) from website's menu trees. In this case, the default child menu and its copies on website 1 and website 2")

    def test_06_menu_active(self):
        Menu = self.env['website.menu']
        website_1 = self.env.ref('base.default_website')
        menu = Menu.create({
            'name': 'Page Specific menu',
            'url': '/contactus',
            'website_id': website_1.id,
        })

        def url_parse_mock(s):
            if isinstance(s, Mock):
                # We end up in this case when `url_parse` is actually called on
                # `request.httprequest.url`. This is simulating as if we were
                # really calling the `_is_active()` method from this endpoint
                # url.
                return url_parse(self.request_url_mock)
            return url_parse(s)

        def test_full_case(a_menu):
            """ This method is testing all the possible flows about URL
            matching:
            - Same domain:
              - no qs & no anchor:
                - Same path -> Active
                - Not same path -> Not active
              - qs:
                - same qs
                  - Same path -> Active
                  - Not same path -> Not active
                - not same qs -> Not active
              - Anchor
                - Same path -> Active
                - Not same path -> Not active
            - Not same domain: -> Not active
            It should receives a URL with no query string and no anchor.
            """
            url = a_menu.url
            self.request_url_mock = 'http://localhost:8069' + url
            with MockRequest(self.env, website=website_1), \
                 patch('odoo.addons.website.models.website_menu.url_parse', new=url_parse_mock):
                self.assertTrue(a_menu._is_active(), "Same path, no domain, no qs, should match")
                a_menu.url = f'{url}#anchor'
                self.assertTrue(a_menu._is_active(), "Same path, no domain, no qs, should match (anchor should be ignored)")
                a_menu.url = f'{url}?qs=1'
                self.assertFalse(a_menu._is_active(), "Same path, no domain, qs mismatch, should not match")
                self.request_url_mock = f'http://localhost:8069{url}?qs=2'
                self.assertFalse(a_menu._is_active(), "Same path, no domain, qs mismatch (not the same val), should not match")
                self.request_url_mock = f'http://localhost:8069{url}?qs=1'
                self.assertTrue(a_menu._is_active(), "Same path, no domain, qs match, should match")
                self.request_url_mock = f'http://localhost:8069{url}?qs=1&qs_extra=1'
                self.assertTrue(a_menu._is_active(), "Same path, no domain, qs subset match, should match")
                a_menu.url = f'http://localhost.com:8069{url}'
                self.request_url_mock = f'http://example.com:8069{url}'
                self.assertFalse(a_menu._is_active(), "Same path, domain mismatch, should not match")
                self.request_url_mock = f'http://localhost.com:8069{url}'
                self.assertTrue(a_menu._is_active(), "Same path, same domain, should match")

        # First, test the full cases with a normal top menu (no child)
        test_full_case(menu)

        # Create the following menu structure:
        # - 2 menus without children: `/` and `#`
        # - 2 menus with children: `/` and `#`, both with a `/contactus` child
        #
        # menu (/)                  menu2 (/)     menu3 (#)                 menu4 (#)
        # - submenu (/contactus)                  - submenu2 (/contactus)
        menu.url = '/'
        menu2 = menu.copy()
        menu3 = menu.copy({'url': '#'})
        menu4 = menu3.copy()
        submenu = Menu.create({
            'name': 'Page Specific menu',
            'url': '/contactus',
            'website_id': website_1.id,
            'parent_id': menu.id
        })
        submenu2 = submenu.copy({'parent_id': menu3.id})

        # Second, test a nested menu configuration (simple URL, no qs/anchor)
        self.request_url_mock = 'http://localhost:8069/'
        with MockRequest(self.env, website=website_1), \
             patch('odoo.addons.website.models.website_menu.url_parse', new=url_parse_mock):
            self.assertFalse(menu._is_active(), "Same path but it's a container menu, its URL shouldn't be considered")
            self.assertTrue(menu2._is_active(), "Same path and no child -> Should be active")
            self.assertFalse(menu3._is_active(), "Not same path + children")
            # Anchor menus are a mistake (unless for container menu) (and
            # shouldn't even be possible to create from frontend), the user
            # forgot to add the path (the menu won't work on pages without the
            # anchor) so the system will prefix it by `/` for the check. This
            # will then become `/#` and since anchors are ignored for the check,
            #  this will match.
            self.assertTrue(menu4._is_active(), "Should match, see comment in code")
            self.assertFalse(submenu._is_active(), "Not same path (2)")
            self.assertFalse(submenu2._is_active(), "Not same path (3)")

            self.request_url_mock = 'http://localhost:8069/contactus'
            self.assertTrue(menu._is_active(), "A child is active (submenu)")
            self.assertFalse(menu2._is_active(), "Not same path (4)")
            self.assertTrue(menu3._is_active(), "A child is active (submenu2)")
            self.assertFalse(menu4._is_active(), "Not same path (5)")
            self.assertTrue(submenu._is_active(), "Same path")
            self.assertTrue(submenu2._is_active(), "Same path (2)")

        # Third, do the same test as the first one but with a child menu, to
        # ensure the behavior remains the same regardless if it is a top menu or
        # a child menu
        test_full_case(submenu)
        # Fourth, do the same test again with a slugified URL, to be sure the
        # anchor and query string are not messing with the slug url compare
        submenu.url = '/sub/slug-3'
        test_full_case(submenu)

        #  Do the same test with a menu that is linked to a page
        result = website_1.new_page(
            name='/sub/page-3',
            add_menu=True,
        )
        menu = Menu.browse(result['menu_id'])
        page = self.env['website.page'].browse(result['page_id'])
        self.assertEqual(menu.url, page.url, "Menu url should be the same than the page url")

        test_full_case(menu.copy())

        with MockRequest(self.env, website=website_1), \
             patch('odoo.addons.website.models.website_menu.url_parse', new=url_parse_mock):

            self.request_url_mock = 'http://localhost:8069/sub/slug-3'
            self.assertFalse(menu._is_active(), "Page linked, same unslug, should not match")

    def test_menu_group_ids(self):
        Menu = self.env['website.menu']
        menu = Menu.create({
            'name': 'Test',
        })
        self.assertEqual(menu.group_ids, self.env['res.groups'])
        menu.group_ids = self.env.ref('base.group_user')
        self.assertEqual(
            menu.group_ids,
            self.env.ref('base.group_user') +
            self.env.ref('website.group_website_designer')
        )

    def test_07_menu_hierarchy_validation(self):
        Menu = self.env['website.menu']
        default_menu = self.env.ref('website.main_menu')

        # Validation 1: Parent menu validation
        self.main_menu = Menu.create({
            'name': 'Main',
            'parent_id': default_menu.id
        })
        self.child_menu_1 = Menu.create({
            'name': 'Child1',
        })
        self.child_menu_1.parent_id = self.main_menu.id

        # Attempt to assign a second child menu as a child of the first child menu,
        # which should raise a UserError due to hierarchy restrictions.
        self.child_menu_2 = Menu.create({
            'name': 'Child2',
        })
        with self.assertRaises(UserError):
            self.child_menu_2.parent_id = self.child_menu_1.id

        # Validation 2: Mega menu validation
        self.mega_menu = Menu.create({
            'name': 'Mega menu',
            'is_mega_menu': True,
            'website_id': self.env.ref('base.default_website').id,
        })
        self.another_menu = Menu.create({
            'name': 'Sample_menu',
            'parent_id': default_menu.id,
        })

        # Attempt to assign a parent to the mega menu and a child to it,
        # which should both raise UserErrors due to mega menu restrictions.
        with self.assertRaises(UserError):
            self.mega_menu.parent_id = self.another_menu.id

        with self.assertRaises(UserError):
            self.another_menu.parent_id = self.mega_menu.id

        # Validation 3: Child menu condition validation
        # Attempt to assign another_menu as a parent of main_menu chain having Child1,
        # which should raise a UserError because a main_menu had child.
        with self.assertRaises(UserError):
            self.main_menu.parent_id = self.another_menu.id

    def test_draft_menu(self):
        Menu = self.env['website.menu']
        Website = self.env['website']
        website = self.env.ref('base.default_website')
        root = website.menu_id
        shop, blog = Menu.create([
            {'name': name, 'url': f'/{name.lower()}', 'parent_id': root.id, 'website_id': website.id}
            for name in ('Shop', 'Blog')
        ])

        # as the menu editor: rename a menu, add one and delete one
        Menu.save_draft(website.id, {
            'data': [
                {'id': shop.id, 'name': 'Draft Shop'},
                {'id': 'menu_new', 'name': 'Draft New', 'url': '/contactus', 'new_window': False, 'sequence': 99, 'parent_id': root.id},
            ],
            'to_delete': [blog.id],
        })
        self.assertEqual(shop.name, 'Shop')
        self.assertTrue(blog.exists())
        self.assertNotIn('Draft New', root.child_id.mapped('name'))

        draft_menus = website.with_context(draft_preview=True).menu_id.child_id
        self.assertIn('Draft Shop', draft_menus.mapped('name'))
        self.assertIn('Draft New', draft_menus.mapped('name'))
        self.assertNotIn(blog, draft_menus._origin)
        tree_ids = [node['fields']['id'] for node in Menu.get_tree(website.id, draft=True)['children']]
        self.assertIn(shop.id, tree_ids)
        self.assertIn('menu_new', tree_ids)

        # changes made to the saved menus meanwhile are kept
        shop.url = '/live-shop'
        live_menu = Menu.create({'name': 'Live', 'url': '/live', 'parent_id': root.id, 'website_id': website.id})

        Website.publish_draft(website.id)
        self.assertEqual(shop.name, 'Draft Shop')
        self.assertEqual(shop.url, '/live-shop')
        self.assertTrue(live_menu.exists())
        self.assertFalse(blog.exists())
        self.assertIn('Draft New', root.child_id.mapped('name'))
        self.assertFalse(website.menu_draft)

        Menu.save_draft(website.id, {'data': [{'id': shop.id, 'name': 'Discarded'}]})
        Website.delete_draft(website.id)
        self.assertFalse(website.menu_draft)
        self.assertEqual(shop.name, 'Draft Shop')

    def test_draft_page(self):
        Website = self.env['website']
        website = self.env.ref('base.default_website').with_context(website_id=self.ref('base.default_website'))

        def new_draft_page(name):
            page_id = website.new_page(name, page_values={'is_published': False, 'created_in_draft': True})['page_id']
            website._add_draft_menu(page_id)
            return self.env['website.page'].browse(page_id)

        page = new_draft_page('Draft Page')
        self.assertFalse(page.is_published)
        self.assertNotIn(page, website.menu_id.child_id.page_id)
        self.assertIn(page.url, website.with_context(draft_preview=True).menu_id.child_id.mapped('url'))

        Website.publish_draft(website.id)
        self.assertTrue(page.is_published)
        self.assertFalse(page.created_in_draft)
        self.env.invalidate_all()
        self.assertIn(page, website.menu_id.child_id.page_id)

        discarded = new_draft_page('Discarded Page')
        Website.delete_draft(website.id)
        self.assertFalse(discarded.exists())

    def test_menu_search(self):
        Menu = self.env['website.menu']
        page_url = '/page_specific'
        website_id = self.ref('base.default_website')
        page = self.env['website.page'].create({
            'url': page_url,
            'website_id': website_id,
            # ir.ui.view properties
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div>Specific View</div>',
            'key': 'test.specific_view',
        })
        page_specific_menu = Menu.create({
            'name': 'Page Specific menu',
            'page_id': page.id,
            'website_id': website_id,
        })
        manual_url = 'https://external_url_menu'
        manual_url_menu = Menu.create({
            'name': 'External url menu',
            'url': manual_url,
            'website_id': website_id,
        })
        res = Menu.search([('url', '=', manual_url)])
        self.assertEqual(res, manual_url_menu)
        res = Menu.search([('url', '=', page_url)])
        self.assertEqual(res, page_specific_menu)

    def test_08_top_level_menu_as_mega_menu(self):
        top_menu = self.env.ref('base.default_website').menu_id
        self.assertFalse(top_menu.parent_id)
        self.assertTrue(top_menu.child_id)

        with self.assertRaises(UserError):
            top_menu.is_mega_menu = True

    def test_09_default_multilevel_menu_for_new_website(self):
        Website = self.env['website']
        Menu = self.env['website.menu']
        default_menu = self.env.ref('website.main_menu')

        # Simulating website.menu created on module install (blog, shop, forum..) that will be created on default menu tree
        # use _load_records to ensure menus are copied to all websites
        Menu._load_records([{
            'xml_id': 'website.test_module_menu',
            'values': {
                'name': 'Module Menu',
                'parent_id': default_menu.id,
            }
        }])
        Menu._load_records([{
            'xml_id': 'website.grand_child_menu',
            'values': {
                'name': 'Grand Child Menu',
                'parent_id': self.env.ref('website.test_module_menu').id,
            }
        }])

        all_websites = self.env['website'].search([])
        template_menus = Menu.search([('website_id', '=', False), ('id', 'child_of', default_menu.id)])
        external_ids = template_menus.get_external_id()
        for template_menu in template_menus:
            # website_helpdesk creates website specific menus manually, throwing off counts
            # website_event creates menus (demo data) without a website too
            # check all template menus by external id instead
            for website in all_websites:
                self.assertTrue(
                    self.env.ref(website._website_xmlid(external_ids.get(template_menu.id)), raise_if_not_found=False),
                    "All default menus should be copied to every website",
                )

        # Ensure new website gets the complete default menu structure
        new_website = Website.create({'name': 'new website'})
        self.assertEqual(len(template_menus), Menu.search_count([('website_id', '=', new_website.id)]), "New website's bootstrapping should have a duplicate default menu tree")

        # Integrity checks
        new_website.invalidate_recordset(['menu_id'])
        for website in all_websites + new_website:
            top = website.menu_id
            self.assertTrue(top and not top.parent_id, f"{website.name} root menu issue")
            sub = top.child_id.filtered(lambda m: m.name == 'Module Menu')
            self.assertEqual(len(sub), 1, f"website {website.name} missing 'Module Menu'")
            self.assertEqual(
                sub.child_id.mapped('name'), ['Grand Child Menu'],
                f"Grand child menu mismatch on website {website.name}",
            )

        self.assertFalse(
            Menu.search([('website_id', '=', False)]).parent_id.website_id,
            "a template menu must not be a child of a website-specific menu",
        )

    def test_10_main_menu_ignores_child_without_website(self):
        website = self.env.ref('base.default_website')
        menu = self.env['website.menu'].create({
            'name': 'No website',
            'url': '/no-website',
            'parent_id': website.menu_id.id,
            'website_id': False,
        })
        self.env.invalidate_all()

        self.assertNotIn(menu, website.menu_id.child_id)


class TestMenuHttp(common.HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.page_url = '/page_specific'
        cls.page = cls.env['website.page'].create({
            'url': cls.page_url,
            'website_id': cls.env.ref('base.default_website').id,
            # ir.ui.view properties
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div>Specific View</div>',
            'key': 'test.specific_view',
        })
        cls.menu = cls.env['website.menu'].create({
            'name': 'Page Specific menu',
            'page_id': cls.page.id,
            'url': cls.page_url,
            'website_id': cls.env.ref('base.default_website').id,
        })
        cls.headers = {"Content-Type": "application/json"}

    def simulate_rpc_save_menu(self, data, to_delete=None):
        self.authenticate("admin", "admin")
        # `Menu.save(self.ref('base.default_website'), {'data': [data], 'to_delete': []})` would have been
        # ideal but need a full frontend context to generate routing maps,
        # router and registry, even MockRequest is not enough
        self.url_open('/web/dataset/call_kw', data=json.dumps({
            "params": {
                'model': 'website.menu',
                'method': 'save',
                'args': [1, {'data': [data], 'to_delete': to_delete or []}],
                'kwargs': {},
            },
        }), headers={"Content-Type": "application/json", "Referer": self.page.get_base_url() + self.page_url})

    def test_01_menu_page_m2o(self):
        # Ensure that the M2o relation tested later in the test is properly set.
        self.assertTrue(self.menu.page_id, "M2o should have been set by the setup")
        # Edit the menu URL to a 'reserved' URL
        data = {
            'id': self.menu.id,
            'parent_id': self.menu.parent_id.id,
            'name': self.menu.name,
            'url': '/website/info',
        }
        self.simulate_rpc_save_menu(data)

        self.assertFalse(self.menu.page_id, "M2o should have been unset as this is a reserved URL.")
        self.assertEqual(self.menu.url, '/website/info', "Menu URL should have changed.")
        self.assertEqual(self.page.url, self.page_url, "Page's URL shouldn't have changed.")

        # 3. Edit the menu URL back to the page URL
        data['url'] = self.page_url
        self.env['website.menu'].save(self.ref('base.default_website'), {'data': [data], 'to_delete': []})
        self.assertEqual(self.menu.page_id, self.page,
                         "M2o should have been set back, as there was a page found with the new URL set on the menu.")
        self.assertTrue(self.page.url == self.menu.url == self.page_url)

    def test_02_menu_anchors(self):
        # Ensure that the M2o relation tested later in the test is properly set.
        self.assertTrue(self.menu.page_id, "M2o should have been set by the setup")
        # Edit the menu URL to an anchor
        data = {
            'id': self.menu.id,
            'parent_id': self.menu.parent_id.id,
            'name': self.menu.name,
            'url': '#anchor',
        }
        self.simulate_rpc_save_menu(data)
        self.assertFalse(self.menu.page_id, "M2o should have been unset as this is an anchor URL.")
        self.assertEqual(self.menu.url, self.page_url + '#anchor', "Page URL should have been properly prefixed with the referer url")
        self.assertEqual(self.page.url, self.page_url, "Page URL should not have changed")

    def test_menu_special_anchors(self):
        data = {
            'id': self.menu.id,
            'parent_id': self.menu.parent_id.id,
            'name': self.menu.name,
        }

        data['url'] = '#top'
        self.simulate_rpc_save_menu(data)
        self.assertEqual(self.menu.url, '#top', "Menu #top anchor without a page prefix")
        self.assertEqual(self.menu._clean_url(), '#top', "Clean URL should not have a prefix for #top anchor")

        data['url'] = '#bottom'
        self.simulate_rpc_save_menu(data)
        self.assertEqual(self.menu.url, '#bottom', "Menu #bottom anchor without a page prefix")
        self.assertEqual(self.menu._clean_url(), '#bottom', "Clean URL should not have a prefix for #bottom anchor")

    def test_03_mega_menu_translate(self):
        # Setup
        self.authenticate('admin', 'admin')
        fr = self.env['res.lang']._activate_lang('fr_FR')
        Menu = self.env['website.menu']
        website = self.env.ref('base.default_website')
        website.language_ids += fr
        menu = Menu.create({
            'name': 'Test Mega Menu Content Translation Edit Mode',
            'mega_menu_content': '<p>something</p>',
            'parent_id': website.menu_id.id,
            'website_id': website.id,
        })
        self.env['ir.module.module']._load_module_terms(['website'], [fr.code])

        # Load cache
        self.url_open('/%s' % fr.url_code)
        self.url_open('/%s?edit_translations=1' % fr.url_code)

        # Translate
        root = html.fromstring(menu.mega_menu_content)
        to_translate = root.text_content()
        sha = sha256(to_translate.encode()).hexdigest()
        payload = self.build_rpc_payload({
            'model': menu._name,
            'record_id': menu.id,
            'field_name': 'mega_menu_content',
            'translations': {fr.code: {sha: 'french_mega_menu_content'}},
        })
        self.url_open('/website/field/translation/update', data=json.dumps(payload), headers=self.headers)
        self.assertIn("french_mega_menu_content",
                      menu.with_context(lang=fr.code, website_id=website.id).mega_menu_content)

        # Checks
        page = self.url_open('/%s' % fr.url_code)
        self.assertIn(b"french_mega_menu_content", page.content)
        page = self.url_open('/%s?edit_translations=1' % fr.url_code)
        self.assertIn(b"french_mega_menu_content", page.content)
