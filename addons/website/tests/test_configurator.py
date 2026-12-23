# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from lxml import etree

import odoo.tests

class TestConfiguratorCommon(odoo.tests.HttpCase):

    def _theme_upgrade_upstream(self):
        # patch to prevent module install/upgrade during tests
        pass

    def setUp(self):
        super().setUp()

        def iap_jsonrpc_mocked_configurator(*args, **kwargs):
            endpoint = args[0]
            params = kwargs.get('params', {})
            language = params.get('lang', 'en_US')
            if endpoint.endswith('/api/website/1/configurator/industries'):
                if language in ('fr_FR', 'pa_GB'):
                    return {"industries": [
                        {"id": 1, "label": "abbey in fr"},
                        {"id": 2, "label": "aboriginal and torres strait islander organisation in fr"},
                        {"id": 3, "label": "aboriginal art gallery in fr"},
                        {"id": 4, "label": "abortion clinic in fr"},
                        {"id": 5, "label": "abrasives supplier in fr"},
                        {"id": 6, "label": "abundant life church in fr"}]}
                else:
                    return {"industries": [
                        {"id": 1, "label": "abbey"},
                        {"id": 2, "label": "aboriginal and torres strait islander organisation"},
                        {"id": 3, "label": "aboriginal art gallery"},
                        {"id": 4, "label": "abortion clinic"},
                        {"id": 5, "label": "abrasives supplier"},
                        {"id": 6, "label": "abundant life church"}]}
            elif '/api/website/2/configurator/recommended_themes' in endpoint:
                return []
            elif '/api/website/2/configurator/custom_resources/' in endpoint:
                return {'images': {}}
            elif '/api/olg/1/generate_placeholder' in endpoint:
                return {"a non existing placeholder": "😠", 'Catchy Headline': 'Welcome to XXXX - Your Super test'}

        iap_patch = patch('odoo.addons.iap.tools.iap_tools.iap_jsonrpc', iap_jsonrpc_mocked_configurator)
        self.startPatcher(iap_patch)

        patcher = patch('odoo.addons.website.models.ir_module_module.IrModuleModule._theme_upgrade_upstream', wraps=self._theme_upgrade_upstream)
        self.startPatcher(patcher)

@odoo.tests.common.tagged('post_install', '-at_install')
class TestConfiguratorTranslation(TestConfiguratorCommon):

    def test_01_configurator_translation(self):
        parseltongue = self.env['res.lang'].create({
            'name': 'Parseltongue',
            'code': 'pa_GB',
            'iso_code': 'pa_GB',
            'url_code': 'pa_GB',
        })
        self.env["base.language.install"].create({
            'overwrite': True,
            'lang_ids': [(6, 0, [parseltongue.id])],
        }).lang_install()
        feature = self.env['website.configurator.feature'].search([('name', '=', 'Privacy Policy')])
        feature.with_context(lang=parseltongue.code).write({'name': 'Parseltongue_privacy'})
        self.env.ref('base.user_admin').write({'lang': parseltongue.code})
        website_fr = self.env['website'].create({
            'name': "New website",
        })
        # disable configurator todo to ensure this test goes through
        active_todo = self.env['ir.actions.todo'].search([('state', '=', 'open')], limit=1)
        active_todo.update({'state': 'done'})
        self.start_tour('/website/force/%s?path=%%2Fwebsite%%2Fconfigurator' % website_fr.id, 'configurator_translation', login='admin')


@odoo.tests.common.tagged('post_install', '-at_install')
class TestConfiguratorApply(TestConfiguratorCommon):

    def setUp(self):
        super().setUp()
        self.env['res.lang']._activate_lang('fr_FR')
        # Add a background picture to the first homepage block, as themes do.
        self.env['ir.ui.view'].create({
            'name': 'Configurator cover shape',
            'type': 'qweb',
            'inherit_id': self.env.ref('website.configurator_homepage_s_cover').id,
            'arch': """
                <xpath expr="//section" position="inside">
                    <div class="o_we_shape" style="background-image: url('/web_editor/shape/web_editor/Airy/04_001.svg');"/>
                </xpath>
            """,
        })

    def _assert_homepage_urls_have_no_lang_prefix(self, website_lang, user_lang):
        website = self.env.ref('website.default_website')
        website.language_ids = self.env.ref('base.lang_en') + self.env.ref('base.lang_fr')
        website.default_lang_id = self.env['res.lang']._lang_get(website_lang)
        self.env['ir.default'].set('res.partner', 'lang', website_lang)
        self.env.ref('base.user_admin').lang = user_lang
        self.authenticate('admin', 'admin', session_extra={'force_website_id': website.id})

        # The URLs are only localized while serving an HTTP request.
        self.make_jsonrpc_request('/web/dataset/call_kw/website/configurator_apply', {
            'model': 'website',
            'method': 'configurator_apply',
            'args': [],
            'kwargs': {
                'industry_id': 1,
                'industry_name': 'abbey',
                'selected_features': [],
                'selected_palette': False,
                'theme_name': 'theme_default',
                'website_purpose': False,
                'website_type': 'business',
            },
        })

        self.env.invalidate_all()
        homepage = self.env['website'].with_context(website_id=website.id).viewref('website.homepage')
        arch = etree.fromstring(homepage.with_context(lang=website_lang).arch)
        self.assertIn('/contactus', arch.xpath('//a/@href'))
        self.assertIn(
            "background-image: url('/web_editor/shape/web_editor/Airy/04_001.svg');",
            arch.xpath('//@style'),
        )

    def test_english_website_built_by_french_user(self):
        self._assert_homepage_urls_have_no_lang_prefix(website_lang='en_US', user_lang='fr_FR')

    def test_french_website_built_by_english_user(self):
        self._assert_homepage_urls_have_no_lang_prefix(website_lang='fr_FR', user_lang='en_US')


@odoo.tests.common.tagged('post_install', '-at_install')
class TestConfiguratorDone(TestConfiguratorCommon):

    def test_configurator_init_changes_nothing(self):
        """ Ensure that reaching the configurator once it has already been
        completed does not modify anything (e.g. does not reset the theme).
        """
        website = self.env['website'].get_current_website()
        theme = self.env['ir.module.module'].create([{
            'name': 'fake_theme',
            'state': 'installed',
        }])
        website.write({
            'theme_id': theme.id,
            'configurator_done': True,
        })
        self.env.flush_all()

        # Test that the database does not change (throws otherwise)
        with self.env.registry.cursor(readonly=True) as cr:
            result = self.env(cr=cr)['website'].configurator_init()

        self.assertEqual(result['redirect_url']['context']['params']['path'], '/')
