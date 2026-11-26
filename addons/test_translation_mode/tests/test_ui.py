"""Translate mode in the browser, end to end.
These tests run the tours of static/tests/tours/, in the web client.
The details are checked by the hoot tests of static/tests/.
This file also checks that the bundles of the apps shown without the web client still exist."""

from odoo.modules.module import get_manifest
from odoo.tests import TransactionCase, tagged

from .common import TranslateModeHttpCase, require_module
from odoo.addons.test_translation_mode.tools.mode import MODULE_NAME

USERS_URL = '/odoo/action-base.action_res_users?debug=translate'


# The bundles of the apps shown without the web client that include translate mode
# (see the manifest), and the module providing each.
APP_BUNDLES = {
    'web.assets_backend': 'web',
    'web.assets_frontend': 'web',
    'point_of_sale._assets_pos': 'point_of_sale',
    'pos_self_order.assets': 'pos_self_order',
    'point_of_sale.customer_display_assets': 'point_of_sale',
    'pos_preparation_display.assets': 'pos_enterprise',
    'hr_attendance.assets_public_attendance': 'hr_attendance',
    'sign.assets_public_sign': 'sign',
    'mail.assets_public': 'mail',
}


@tagged('post_install', '-at_install')
class TestAppBundles(TransactionCase):

    def test_app_bundles_exist(self):
        """The bundles translate mode is included in are defined by their apps.
        If one were renamed there, the include would silently make a new bundle of its own,
        loaded by no page."""
        included = {
            bundle for bundle, assets in get_manifest(MODULE_NAME)['assets'].items()
            if ('include', 'test_translation_mode._assets_always') in assets
        }
        self.assertEqual(included, set(APP_BUNDLES))
        for bundle, module in APP_BUNDLES.items():
            # Only the apps of the addons paths (e.g. not those of Enterprise).
            if get_manifest(module):
                with self.subTest(bundle=bundle):
                    self.assertIn(bundle, get_manifest(module).get('assets', {}))

    def test_session_debug_before_module_loader(self):
        """The debug mode of the session is kept before the module loader clears it, in every app."""
        bundles = ['web.assets_frontend_minimal']
        bundles += [bundle for bundle, module in APP_BUNDLES.items() if module in self.env.registry._init_modules]
        for bundle in bundles:
            with self.subTest(bundle=bundle):
                files = [file['url'] for file in self.env['ir.qweb']._get_asset_bundle(bundle, css=False).files]
                loaders = [i for i, url in enumerate(files) if url.endswith('/web/static/src/module_loader.js')]
                if loaders:
                    self.assertTrue(files[loaders[0] - 1].endswith('/session_debug.js'))


@tagged('post_install', '-at_install')
class TestTranslateModeUi(TranslateModeHttpCase):

    translated_modules = ['base', 'web']

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.user_admin').lang = 'fr_FR'

    def test_web_client(self):
        self.start_tour(USERS_URL, 'test_translation_mode_web_client', login='admin')

    def test_spreadsheet_export(self):
        require_module(self, 'spreadsheet')
        self.start_tour('/odoo?debug=translate', 'test_translation_mode_spreadsheet_export', login='admin')
