# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from odoo.addons.base.models.ir_module import IrModuleModule
from odoo.addons.base_import_module.tests.common import archive, manifest_content

THEME_FILES = [
    ('theme_imported/__manifest__.py', manifest_content(
        name='Imported Theme',
        category='Theme/Creative',
        depends=['website'],
        data=['data/ir_asset.xml', 'data/theme_post_copy.xml', 'views/snippets.xml'],
        images=['static/description/imported_screenshot.webp'],
        theme_customizations={
            'website.s_text_block': {'background': {'color': 'o_cc2'}},
        },
    )),
    ('theme_imported/data/ir_asset.xml', b"""<odoo>
        <asset id="primary_variables_scss" name="Primary variables SCSS">
            <bundle>web._assets_primary_variables</bundle>
            <path>/theme_imported/static/src/scss/primary_variables.scss</path>
        </asset>
    </odoo>"""),
    ('theme_imported/data/theme_post_copy.xml', b"""<odoo>
        <record id="theme_post_copy" model="ir.actions.server">
            <field name="name">Imported Theme: configure website</field>
            <field name="model_id" ref="website.model_website"/>
            <field name="state">code</field>
            <field name="code">
utils = env['theme.utils']
utils.disable_view('website.header_call_to_action')
if record.name == 'Imported Theme Website':
    utils.enable_view('website.template_header_hamburger')
    utils.enable_asset('website.ripple_effect_scss')
            </field>
        </record>
    </odoo>"""),
    ('theme_imported/views/snippets.xml', b"""<odoo>
        <template id="s_cover" inherit_id="website.s_cover">
            <xpath expr="//h1" position="replace">
                <h1>Imported cover</h1>
            </xpath>
        </template>
    </odoo>"""),
    ('theme_imported/static/src/scss/primary_variables.scss', b"$o-theme-imported: true;"),
    ('theme_imported/static/description/imported_screenshot.webp', b"RIFF"),
]


@tagged('post_install', '-at_install')
class TestImportTheme(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env['website'].create({'name': 'Imported Theme Website'})
        cls.Module = cls.env['ir.module.module'].with_context(website_id=cls.website.id)

    def setUp(self):
        super().setUp()
        # Actual module operations are forbidden in tests: run the function
        # directly, the registry reload is not needed for imported themes.
        patcher = patch.object(
            IrModuleModule, '_button_immediate_function',
            lambda self, function: function(self),
        )
        self.startPatcher(patcher)

    def _get_website_view(self):
        return self.env['ir.ui.view'].search([
            ('key', '=', 'theme_imported.s_cover'),
            ('website_id', '=', self.website.id),
        ])

    def _get_website_asset(self):
        return self.env['ir.asset'].search([
            ('path', '=', '/theme_imported/static/src/scss/primary_variables.scss'),
            ('website_id', '=', self.website.id),
        ])

    def _get_website_config(self, website):
        """ Return the (hamburger header, header call to action, ripple effect)
        activity on ``website``: what the theme's server action changes. """
        View = self.env['ir.ui.view'].with_context(website_id=website.id, active_test=False)
        Asset = self.env['ir.asset'].with_context(active_test=False)
        return (
            View._get_template_view('website.template_header_hamburger').active,
            View._get_template_view('website.header_call_to_action').active,
            Asset.search([
                ('key', '=', 'website.ripple_effect_scss'),
                ('website_id', 'in', [False, website.id]),
            ], order='website_id', limit=1).active,
        )

    def test_import_theme(self):
        other_website = self.env['website'].create({'name': 'Other Website'})
        self.Module._import_zipfile(archive(THEME_FILES))

        theme = self.Module.search([('name', '=', 'theme_imported')], limit=1)
        self.assertEqual(theme.state, 'installed')
        self.assertTrue(theme.imported)
        self.assertIn(theme, self.Module.search(self.Module.get_themes_domain()))

        theme_view = self.env['theme.ir.ui.view'].search([('key', '=', 'theme_imported.s_cover')])
        self.assertTrue(theme_view)
        theme_asset = self.env['theme.ir.asset'].search([('path', 'like', '%theme_imported/%')])
        self.assertEqual(theme_asset.path, '/theme_imported/static/src/scss/primary_variables.scss')
        self.assertFalse(self._get_website_view())
        self.assertEqual(self._get_website_config(self.website), (False, True, False))
        self.assertEqual(self._get_website_config(other_website), (False, True, False))

        self.assertFalse(theme.get_module_info('theme_imported'))
        manifest = theme._get_manifest(theme.name)
        self.assertEqual(
            manifest['theme_customizations'],
            {'website.s_text_block': {'background': {'color': 'o_cc2'}}},
        )
        self.assertNotIn('data', manifest, "only the manifest keys used by website are stored")
        self.assertEqual(
            theme.image_ids.mapped('url'),
            ['/theme_imported/static/description/imported_screenshot.webp'],
        )

        theme.button_choose_theme()
        self.assertEqual(self.website.theme_id, theme)
        website_view = self._get_website_view()
        self.assertEqual(website_view.theme_template_id, theme_view)
        self.assertIn('Imported cover', website_view.arch)
        self.assertEqual(self._get_website_asset().theme_template_id, theme_asset)

        self.assertEqual(self._get_website_config(self.website), (True, False, True))
        self.assertEqual(self._get_website_config(other_website), (False, True, False))
        self.assertFalse(
            self.env.ref('website.template_header_hamburger').active,
            "the generic view is not changed, only the website one",
        )

        theme.with_context(website_id=other_website.id).button_choose_theme()
        self.assertEqual(self._get_website_config(other_website), (False, False, False))

        new_files = [
            (name, content.replace(b'Imported cover', b'Imported cover v2'))
            for name, content in THEME_FILES
        ]
        self.Module._import_zipfile(archive(new_files))
        for website in self.website + other_website:
            self.assertIn(
                'Imported cover v2',
                self.env['ir.ui.view'].search([
                    ('key', '=', 'theme_imported.s_cover'),
                    ('website_id', '=', website.id),
                ]).arch,
            )

        theme.button_remove_theme()
        self.assertFalse(self.website.theme_id)
        self.assertFalse(self._get_website_view())
        self.assertFalse(self._get_website_asset())
