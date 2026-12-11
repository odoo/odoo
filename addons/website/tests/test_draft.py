# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.website.tools import is_draft_active


@tagged('-at_install', 'post_install')
class TestDraft(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        website = cls.env.ref('base.default_website')
        cls.website = website.with_context(website_id=website.id)
        cls.env['ir.config_parameter'].sudo().set_bool('website.allow_draft_preview', True)
        cls.page = cls.env['website.page'].browse(
            cls.website.new_page('Draft Test', page_values={'is_published': True})['page_id']
        )
        cls.view = cls.page.view_id.with_context(website_id=website.id)
        cls.view.arch = (
            f'<t t-name="{cls.view.key}"><t t-call="website.layout">'
            '<div id="wrap"><p>Live content</p></div>'
            '<div id="oe_structure_draft_test" class="oe_structure"/>'
            '</t></t>'
        )

    def _edit_draft(self, text):
        self.view.save(f'<div id="wrap"><p>{text}</p></div>', xpath='/t/t/div[1]', draft=True)

    def _get_page(self, params=''):
        response = self.url_open(self.page.url + params)
        self.assertEqual(response.status_code, 200)
        return response.text

    def test_draft_preview_access(self):
        self._edit_draft('Draft content')

        # the visitors never get the draft
        self.assertIn('Live content', self._get_page())
        self.assertIn('Live content', self._get_page('?draft_preview=1'))

        new_test_user(self.env, 'draft_portal', groups='base.group_portal')
        self.authenticate('draft_portal', 'draft_portal')
        self.assertIn('Live content', self._get_page('?draft_preview=1'))

        # a designer only gets it when asking for it
        self.authenticate('admin', 'admin')
        self.assertIn('Live content', self._get_page())
        draft_page = self._get_page('?draft_preview=1')
        self.assertIn('Draft content', draft_page)
        self.assertNotIn('Live content', draft_page)
        self.assertIn('data-draft-preview="1"', draft_page)
        self.assertIn('data-has-draft="1"', draft_page)

        self.env['ir.config_parameter'].sudo().set_bool('website.allow_draft_preview', False)
        self.assertIn('Live content', self._get_page('?draft_preview=1'))

    def test_publish_draft(self):
        self._edit_draft('Draft content')
        self.website.publish_draft()

        self.assertIn('Draft content', self.view.arch)
        self.assertFalse(self.view.arch_draft)
        self.assertFalse(self.website._has_draft())
        self.assertIn('Draft content', self._get_page())

    def test_discard_draft(self):
        self._edit_draft('Draft content')
        self.website.delete_draft()

        self.assertIn('Live content', self.view.arch)
        self.assertIn('Live content', self.view.with_context(draft_preview=True).arch)
        self.assertFalse(self.view.arch_draft)
        self.assertFalse(self.website._has_draft())

    def _edit_other_page_draft(self):
        """ Add a second page, edit it in the draft and return its view. """
        page = self.env['website.page'].browse(
            self.website.new_page('Draft Other', page_values={'is_published': True})['page_id']
        )
        view = page.view_id.with_context(website_id=self.website.id)
        view.arch = (
            f'<t t-name="{view.key}"><t t-call="website.layout">'
            '<div id="wrap"><p>Other live</p></div>'
            '</t></t>'
        )
        view.save('<div id="wrap"><p>Other draft</p></div>', xpath='/t/t/div', draft=True)
        return view

    def test_publish_page(self):
        self._edit_draft('Draft content')
        other_view = self._edit_other_page_draft()
        Assets = self.env['website.assets'].with_context(website_id=self.website.id)
        Assets.make_scss_customization(
            '/website/static/src/scss/options/colors/user_color_palette.scss',
            {'o-color-1': '#0b1e2d'},
            draft=True,
        )
        changes_left = self.website.publish_draft(view_key=self.view.key)

        self.assertIn('Draft content', self.view.arch)
        self.assertIn('Other live', other_view.arch)
        self.assertEqual({change['type'] for change in changes_left}, {'page', 'theme'})
        self.assertIn('Draft Other', [change['name'] for change in changes_left])
        self.assertTrue(Assets._get_draft_attachments(self.website.id))

        self.assertFalse(self.website.publish_draft())
        self.assertIn('Other draft', other_view.arch)
        self.assertFalse(self.website._has_draft())

    def test_discard_page(self):
        self._edit_draft('Draft content')
        other_view = self._edit_other_page_draft()
        changes_left = self.website.delete_draft(view_key=self.view.key)

        self.assertEqual([change['name'] for change in changes_left], ['Draft Other'])
        self.assertFalse(self.view.arch_draft)
        self.assertIn('Other draft', other_view.with_context(draft_preview=True).arch)

    def test_discard_page_created_in_draft(self):
        page = self.env['website.page'].browse(self.website.new_page(
            'Created in draft', page_values={'is_published': False, 'created_in_draft': True},
        )['page_id'])
        self.website._add_draft_menu(page.id)
        self._edit_draft('Draft content')
        self.website.delete_draft(view_key=page.key)

        self.assertFalse(page.exists())
        self.assertFalse(self.website.sudo().menu_draft, "The draft menu of a deleted page cannot be published")
        self.assertIn('Draft content', self.view.with_context(draft_preview=True).arch)

    def _drop_block_in_draft(self):
        """ Drop a block in the empty structure of the page, which is saved
        in a new view. """
        self.view.save(
            '<div id="oe_structure_draft_test" class="oe_structure"><section><p>Dropped block</p></section></div>',
            xpath='/t/t/div[2]',
            draft=True,
        )
        structure_view = self.env['ir.ui.view'].search([('key', '=', f'{self.view.key}_oe_structure_draft_test')])
        self.assertEqual(len(structure_view), 1)
        return structure_view

    def test_draft_new_structure_view(self):
        structure_view = self._drop_block_in_draft()

        self.assertFalse(structure_view.arch_db, "The view of a block dropped in the draft has no live arch")
        self.assertNotIn('Dropped block', self._get_page())
        self.authenticate('admin', 'admin')
        self.assertIn('Dropped block', self._get_page('?draft_preview=1'))

        self.website.publish_draft()
        self.assertIn('Dropped block', structure_view.arch_db)
        self.assertFalse(structure_view.arch_draft)
        self.assertIn('Dropped block', self._get_page())

    def test_discard_new_structure_view(self):
        structure_view = self._drop_block_in_draft()
        self.website.delete_draft()

        self.assertFalse(structure_view.exists())
        self.assertNotIn('Dropped block', self._get_page())

    def test_draft_customize_views(self):
        View = self.env['ir.ui.view']
        enabled, disabled = View.create([{
            'name': name,
            'type': 'qweb',
            'key': f'test.draft_customize_{name}',
            'website_id': self.website.id,
            'inherit_id': self.view.id,
            'mode': 'extension',
            'active': active,
            'arch': f'<xpath expr="//div[@id=\'wrap\']" position="inside"><p>Option {name}</p></xpath>',
        } for name, active in (('enabled', True), ('disabled', False))])
        keys = (enabled + disabled).mapped('key')

        self.website._toggle_customize_data(enable=[disabled.key], disable=[enabled.key], draft=True)
        self.assertTrue(enabled.active)
        self.assertFalse(disabled.active)
        self.assertFalse(is_draft_active(enabled))
        self.assertTrue(is_draft_active(disabled))
        draft_arch = self.view.with_context(draft_preview=True)._get_combined_arch()
        self.assertEqual(draft_arch.xpath('//p/text()'), ['Live content', 'Option disabled'])
        self.assertEqual(self.view._get_combined_arch().xpath('//p/text()'), ['Live content', 'Option enabled'])

        self.website.delete_draft()
        self.assertTrue(enabled.active)
        self.assertFalse(disabled.active)
        self.assertEqual(self.website._get_customize_data(keys).mapped('active_draft'), [-1, -1])

        self.website._toggle_customize_data(enable=[disabled.key], disable=[enabled.key], draft=True)
        self.website.publish_draft()
        self.assertFalse(enabled.active)
        self.assertTrue(disabled.active)
        self.assertEqual(self.website._get_customize_data(keys).mapped('active_draft'), [-1, -1])

    def test_draft_assets_access(self):
        self.env['website.assets'].with_context(website_id=self.website.id).make_scss_customization(
            '/website/static/src/scss/options/colors/user_color_palette.scss',
            {'o-color-1': '#0b1e2d'},
            draft=True,
        )
        IrQweb = self.env['ir.qweb'].with_context(website_id=self.website.id)
        [live_url] = [url for url in IrQweb._get_asset_link_urls('web.assets_frontend') if url.endswith('.css')]
        [draft_url] = [
            url for url in IrQweb.with_context(draft_preview=True)._get_asset_link_urls('web.assets_frontend')
            if url.endswith('.css')
        ]
        self.assertIn(f'/web/assets/{self.website.id}/draft/', draft_url)
        self.assertNotIn('/draft/', live_url)

        self.assertEqual(self.url_open(draft_url).status_code, 404, "The visitors must not get the draft assets")
        self.authenticate('admin', 'admin')
        response = self.url_open(draft_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('#0b1e2d', response.text.lower())

    def test_draft_preview_tour(self):
        self.start_tour(
            self.env['website'].get_client_action_url(self.page.url, True),
            'website_draft_preview',
            login='admin',
        )
        self.assertIn('Draft content', self.view.arch)
        self.assertFalse(self.website._has_draft())

    def test_edit_another_page_tour(self):
        self.view.arch = self.view.arch.replace(
            '<p>Live content</p>',
            '<p>Live content</p><p><a href="/contactus">Contact us</a></p>',
        )
        self.start_tour(
            self.env['website'].get_client_action_url(self.page.url, True),
            'website_draft_edit_another_page',
            login='admin',
        )
        self.assertIn('Live content', self.view.arch)
        self.assertIn('Draft content', self.view.with_context(draft_preview=True).arch)
