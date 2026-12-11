# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.website.models import website_version

SCSS_URL = '/website/static/src/scss/options/user_values.scss'


@tagged('-at_install', 'post_install')
class TestWebsiteVersion(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        website = cls.env.ref('base.default_website')
        cls.website = website.with_context(website_id=website.id)
        cls.env['ir.config_parameter'].sudo().set_bool('website.allow_draft_preview', True)
        cls.Version = cls.env['website.version']
        cls.Assets = cls.env['website.assets'].with_context(website_id=website.id)
        cls.page, cls.other_page = (cls._new_page(name) for name in ('Version Test', 'Version Other'))
        cls.view = cls.page.view_id.with_context(website_id=website.id)
        cls.other_view = cls.other_page.view_id.with_context(website_id=website.id)

    @classmethod
    def _new_page(cls, name):
        page = cls.env['website.page'].browse(
            cls.website.new_page(name, page_values={'is_published': True})['page_id']
        )
        page.view_id.arch = (
            f'<t t-name="{page.view_id.key}"><t t-call="website.layout">'
            '<div id="wrap"><p>Original</p></div>'
            '</t></t>'
        )
        return page

    def _edit_draft(self, view, text):
        view.save(f'<div id="wrap"><p>{text}</p></div>', xpath='/t/t/div', draft=True)

    def _publish(self, text):
        """ Publish a change of the page and return its version. """
        self._edit_draft(self.view, text)
        self.website.publish_draft()
        return self._get_versions()[-1]

    def _get_versions(self):
        return self.Version.search([('website_id', '=', self.website.id)], order='id')

    def _get_text(self, view, **context):
        return view.with_context(**context)._get_combined_arch().xpath('string(//p)')

    def test_versions_of_publications(self):
        self.website.publish_draft()
        self.assertFalse(self._get_versions(), "Publishing nothing must not add a version")

        first = self._publish('First')
        original = self._get_versions()[0]
        self.assertEqual(self._get_versions(), original + first)
        self.assertEqual(original.name, 'Original version')
        second = self._publish('Second')
        self.assertEqual(self._get_versions(), original + first + second)

        self.assertEqual(self._get_text(self.view, website_version=original.id), 'Original')
        self.assertEqual(self._get_text(self.view, website_version=first.id), 'First')
        self.assertEqual(self._get_text(self.view, website_version=second.id), 'Second')
        self.assertEqual(self._get_text(self.view), 'Second')
        # the views that no publication changed are the live ones
        self.assertEqual(self._get_text(self.other_view, website_version=original.id), 'Original')

    def test_version_preview_access(self):
        first = self._publish('First')
        original = self._get_versions()[0]
        url = f'{self.page.url}?website_version={original.id}'

        self.assertIn('First', self.url_open(url).text, "The visitors only get the live website")

        self.authenticate('admin', 'admin')
        page = self.url_open(url).text
        self.assertIn('Original', page)
        self.assertNotIn('First', page)
        self.assertIn(f'data-website-version="{original.id}"', page)
        self.assertIn('First', self.url_open(f'{self.page.url}?website_version={first.id}').text)

        other_website = self.env['website'].create({'name': 'Other website'})
        other_version = self.Version.sudo().create({'website_id': other_website.id})
        page = self.url_open(f'{self.page.url}?website_version={other_version.id}').text
        self.assertIn('First', page, "The version of another website must be ignored")
        self.assertNotIn('data-website-version', page)

    def test_history(self):
        self._publish('First')
        self._edit_draft(self.other_view, 'Other draft')
        history = self.Version.get_history(self.website.id)

        self.assertEqual([change['name'] for change in history['draft_changes']], ['Version Other'])
        self.assertEqual(history['limit'], website_version.VERSION_LIMIT)
        last, original = history['versions']
        self.assertEqual(original['name'], 'Original version')
        self.assertFalse(original['changes'])
        self.assertEqual(
            [(change['type'], change['name'], change['key']) for change in last['changes']],
            [('page', 'Version Test', self.view.key)],
        )
        self.assertEqual(last['author']['id'], self.env.uid)

    def test_restore_website(self):
        self._publish('First')
        original = self._get_versions()[0]
        self._edit_draft(self.other_view, 'Other draft')
        original.restore()

        self.assertEqual(self._get_text(self.view), 'First', "Restoring must not change the live website")
        self.assertEqual(self._get_text(self.view, draft_preview=True), 'Original')
        self.assertFalse(self.other_view.arch_draft, "Restoring the website replaces its whole draft")

        self.website.publish_draft()
        self.assertEqual(self._get_text(self.view), 'Original')
        self.assertEqual(len(self._get_versions()), 3, "Publishing a restored version adds a version")

    def test_restore_page(self):
        self._edit_draft(self.other_view, 'Other first')
        first = self._publish('First')
        self._edit_draft(self.other_view, 'Other second')
        self._publish('Second')
        self._edit_draft(self.other_view, 'Other draft')
        first.restore(view_key=self.view.key)

        self.assertEqual(self._get_text(self.view, draft_preview=True), 'First')
        self.assertEqual(self._get_text(self.view), 'Second')
        self.assertEqual(
            self._get_text(self.other_view, draft_preview=True), 'Other draft',
            "Restoring a page keeps the draft of the other ones",
        )

    def test_restore_latest_version(self):
        latest = self._publish('First')
        latest.restore()
        self.assertFalse(self.website._has_draft(), "The latest version is the live website")

    def test_publish_page(self):
        self._edit_draft(self.view, 'Draft')
        self._edit_draft(self.other_view, 'Other draft')
        self.Assets.make_scss_customization(SCSS_URL, {'test-version': "'draft'"}, draft=True)
        self.website.publish_draft(view_key=self.view.key)

        version = self._get_versions()[-1]
        self.assertEqual(version.line_ids.mapped('res_model'), ['ir.ui.view'])
        self.assertEqual(version.line_ids.res_id, self.view.id)

    def test_discard_page(self):
        self._edit_draft(self.view, 'Draft')
        self.website.delete_draft(view_key=self.view.key)

        self.assertFalse(self._get_versions(), "Discarding must not add a version")

    def test_menu_versions(self):
        Menu = self.env['website.menu']
        root = self.website.menu_id
        kept, deleted = Menu.create([
            {'name': name, 'url': f'/{name.lower()}', 'parent_id': root.id, 'website_id': self.website.id}
            for name in ('Kept', 'Deleted')
        ])
        Menu.save_draft(self.website.id, {
            'data': [
                {'id': kept.id, 'name': 'Renamed'},
                {'id': 'menu_new', 'name': 'Added', 'url': '/added', 'new_window': False, 'sequence': 99, 'parent_id': root.id},
            ],
            'to_delete': [deleted.id],
        })
        self.website.publish_draft()
        original = self._get_versions()[0]
        self.assertEqual(kept.name, 'Renamed')

        def menu_names(**context):
            return self.website.with_context(**context).menu_id.child_id.mapped('name')

        names = menu_names(website_version=original.id)
        self.assertIn('Kept', names)
        self.assertIn('Deleted', names)
        self.assertNotIn('Added', names)

        original.restore()
        self.assertEqual(kept.name, 'Renamed', "Restoring must not change the live menu")
        self.assertEqual(menu_names(draft_preview=True), names)

        self.website.publish_draft()
        self.env.invalidate_all()
        self.assertEqual(menu_names(), names)

    def test_theme_versions(self):
        def customize(value):
            self.Assets.make_scss_customization(SCSS_URL, {'test-version': f"'{value}'"}, draft=True)
            self.website.publish_draft()
            return self._get_versions()[-1]

        def draft_content():
            return self.Assets._get_draft_attachments(self.website.id).raw.decode()

        first = customize('first')
        original = self._get_versions()[0]
        customize('second')
        custom_url = self.Assets._make_custom_asset_url(SCSS_URL, 'web.assets_frontend')
        self.assertIn("'second'", self.Assets._get_content_from_url(custom_url).decode())

        first.restore()
        self.assertIn("'first'", draft_content())
        self.assertIn("'second'", self.Assets._get_content_from_url(custom_url).decode())

        original.restore()
        self.assertNotIn('test-version', draft_content(), "The file was not customized at the original version")

        self.website.publish_draft()
        self.assertNotIn('test-version', self.Assets._get_content_from_url(custom_url).decode())

    def test_old_versions_are_deleted(self):
        versions = self.Version
        for text in ('First', 'Second', 'Third'):
            versions |= self._publish(text)
        with patch.object(website_version, 'VERSION_LIMIT', 2):
            self.Version._gc_versions()

        self.assertEqual(self._get_versions(), versions[1:])
        self.assertEqual(self._get_text(self.view, website_version=versions[1].id), 'Second')

    def test_restore_requires_draft(self):
        version = self._publish('First')
        self.env['ir.config_parameter'].sudo().set_bool('website.allow_draft_preview', False)
        with self.assertRaises(UserError):
            version.restore()

    def test_versions_access(self):
        version = self._publish('First')
        user = new_test_user(self.env, 'version_user', groups='base.group_user')
        with self.assertRaises(AccessError):
            self.Version.with_user(user).get_history(self.website.id)
        with self.assertRaises(AccessError):
            version.with_user(user).restore()

        designer = new_test_user(self.env, 'version_designer', groups='website.group_website_designer')
        version.with_user(designer).name = 'Before the sales'
        self.assertEqual(self.Version.with_user(designer).get_history(self.website.id)['versions'][0]['name'], 'Before the sales')
        with self.assertRaises(AccessError):
            version.with_user(designer).unlink()
