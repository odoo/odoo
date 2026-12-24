# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

import odoo.tests
from odoo.tests.common import JsonRpcException, new_test_user
from odoo.tools import mute_logger

USER_VALUES_URL = '/website/static/src/scss/options/user_values.scss'
PALETTE_URL = '/website/static/src/scss/options/colors/user_color_palette.scss'
THEME_PALETTE_URL = '/website/static/src/scss/options/colors/user_theme_color_palette.scss'


@odoo.tests.common.tagged('post_install', '-at_install')
class TestThemePreviewCss(odoo.tests.HttpCase):

    def setUp(self):
        super().setUp()
        self.website = self.env['website'].browse(self.ref('base.default_website'))
        self.Assets = self.env['website.assets'].with_context(website_id=self.website.id)

    def _get_preview_css(self, values_by_url):
        # A whole frontend compile: longer than the default timeout on slow machines.
        return self.make_jsonrpc_request('/website/theme_preview_css', {'values_by_url': values_by_url}, timeout=60)

    def _count_records(self):
        return [self.env[model].search_count([]) for model in ('ir.attachment', 'ir.asset')]

    def test_preview_css(self):
        self.Assets.make_scss_customization(USER_VALUES_URL, {'font-size-base': '1.0625rem'})
        records = self._count_records()
        saved_content = self.Assets._get_scss_content(USER_VALUES_URL)
        self.authenticate('admin', 'admin')

        css = self._get_preview_css({
            USER_VALUES_URL: {'font-size-base': '1.1875rem'},
            PALETTE_URL: {'o-color-1': '#0a1b2c'},
        })['css']
        self.assertRegex(css, r'--font-size-base:\s*1\.1875rem')
        self.assertNotRegex(css, r'--font-size-base:\s*1\.0625rem')
        self.assertRegex(css, r'--o-color-1:\s*#0a1b2c')
        # Nothing written: the saved customization stays as it was.
        self.assertEqual(self._count_records(), records)
        self.assertEqual(self.Assets._get_scss_content(USER_VALUES_URL), saved_content)

    def test_preview_css_same_as_saved(self):
        # Resets of the palette switch included.
        self.Assets.make_scss_customization(PALETTE_URL, {'o-color-1': '#0a1b2c'})
        self.Assets.make_scss_customization(THEME_PALETTE_URL, {'success': '#1b2c3d', 'alpha': '#2c3d4e'})
        self.Assets.make_scss_customization(USER_VALUES_URL, {'o-cc1-bg-gradient': 'linear-gradient(#111, #222)'})
        self.authenticate('admin', 'admin')
        values_by_url = {
            USER_VALUES_URL: {'color-palettes-name': "'base-2'", 'headings-font': "'Raleway'"},
            PALETTE_URL: {'o-color-2': '#3d4e5f'},
        }
        preview_css = self._get_preview_css(values_by_url)['css']
        for url, values in values_by_url.items():
            self.Assets.make_scss_customization(url, values)
        saved_css = self.Assets.env['ir.qweb']._get_asset_bundle(
            'web.assets_frontend', js=False, assets_params={'website_id': self.website.id},
        ).css().raw.decode()
        # The customized files have another name once saved.
        preview_css, saved_css = (re.sub(r'/\*.*?\*/', '', css, flags=re.DOTALL) for css in (preview_css, saved_css))
        self.assertTrue(preview_css == saved_css, "The preview should be the CSS the save writes")

    def test_preview_css_font_urls(self):
        self.authenticate('admin', 'admin')
        font_urls = self._get_preview_css({USER_VALUES_URL: {'headings-font': "'Raleway'"}})['font_urls']
        self.assertTrue(any('family=Raleway:' in url for url in font_urls))
        self.assertFalse(any('family=Raleway:' in url for url in self.website._get_font_urls()))

    def test_preview_css_compile_error(self):
        self.authenticate('admin', 'admin')
        with mute_logger('odoo.addons.base.models.assetsbundle', 'odoo.http'):
            with self.assertRaisesRegex(JsonRpcException, 'UserError'):
                self._get_preview_css({USER_VALUES_URL: {'font-size-base': 'calc(1rem +'}})

    def test_preview_css_designers_only(self):
        new_test_user(self.env, login='restricted', groups='base.group_user,website.group_website_restricted_editor')
        self.authenticate('restricted', 'restricted')
        with mute_logger('odoo.http'):
            with self.assertRaisesRegex(JsonRpcException, 'Forbidden'):
                self._get_preview_css({USER_VALUES_URL: {'font-size-base': '1.1875rem'}})
