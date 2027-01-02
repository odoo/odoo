# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re
from urllib.parse import urlsplit

import odoo.tests

from odoo.tests.common import Opener


@odoo.tests.common.tagged('post_install', '-at_install')
class TestWebsiteAssets(odoo.tests.HttpCase):

    def test_01_multi_domain_assets_generation(self):
        Website = self.env['website']
        Attachment = self.env['ir.attachment']
        # Create an additional website to ensure it works in multi-website setup
        Website.create({'name': 'Second Website'})
        # Simulate single website DBs: make sure other website do not interfer
        # (We can't delete those, constraint will most likely be raised)
        [w.write({'domain': f'inactive-{w.id}.test'}) for w in Website.search([])]
        # Don't use HOST, hardcode it so it doesn't get changed one day and make
        # the test useless
        domain_1 = f"http://127.0.0.1:{self.http_port()}"
        domain_2 = f"http://localhost:{self.http_port()}"
        self.env.ref('base.default_website').domain = domain_1

        self.authenticate('admin', 'admin')
        self.env['website.assets'].with_context(website_id=self.ref('base.default_website')).make_scss_customization(
            '/website/static/src/scss/options/colors/user_color_palette.scss',
            {"o-cc1-bg": "'400'"},
        )

        def get_last_backend_asset_attach_id():
            return Attachment.search([
                ('name', '=', 'web.assets_backend.min.js'),
            ], order="id desc", limit=1).id

        def check_asset():
            self.assertEqual(last_backend_asset_attach_id, get_last_backend_asset_attach_id())

        last_backend_asset_attach_id = get_last_backend_asset_attach_id()

        # The first call will generate the assets and populate the cache and
        # take ~100 SQL Queries (~cold state).
        # Any later call to `/web`, regardless of the domain, will take only
        # ~10 SQL Queries (hot state).
        # Without the calls the `check_asset()` (which would raise early and
        # would not call other `url_open()`) and before the fix coming with this
        # test, here is the logs:
        #      "GET /web HTTP/1.1" 200 - 222 0.135 3.840  <-- 222 Queries, ~4s
        #      "GET /web HTTP/1.1" 200 - 181 0.101 3.692  <-- 181 Queries, ~4s
        #      "GET /web HTTP/1.1" 200 - 215 0.121 3.704  <-- 215 Queries, ~4s
        #      "GET /web HTTP/1.1" 200 - 181 0.100 3.616  <-- 181 Queries, ~4s
        # After the fix, here is the logs:
        #      "GET /web HTTP/1.1" 200 - 101 0.043 0.353  <-- 101 Queries, ~0.3s
        #      "GET /web HTTP/1.1" 200 - 11 0.004 0.007   <--  11 Queries, ~10ms
        #      "GET /web HTTP/1.1" 200 - 11 0.003 0.005   <--  11 Queries, ~10ms
        #      "GET /web HTTP/1.1" 200 - 11 0.003 0.008   <--  11 Queries, ~10ms
        self.url_open(domain_1 + '/odoo')
        check_asset()
        self.url_open(domain_2 + '/odoo')
        check_asset()
        self.url_open(domain_1 + '/odoo')
        check_asset()
        self.url_open(domain_2 + '/odoo')
        check_asset()
        self.url_open(domain_1 + '/odoo')
        check_asset()

    def test_02_t_cache_invalidation(self):
        self.authenticate(None, None)
        page = self.url_open('/').text # add to cache
        public_assets_links = re.findall(r'(/web/assets/\d+/\w{7}/web.assets_frontend\..+)"/>', page)
        self.assertTrue(public_assets_links)
        self.authenticate('admin', 'admin')
        page = self.url_open('/').text
        admin_assets_links = re.findall(r'(/web/assets/\d+/\w{7}/web.assets_frontend\..+)"/>', page)
        self.assertTrue(admin_assets_links)

        self.assertEqual(public_assets_links, admin_assets_links)

        snippets = self.env['ir.asset'].search([
            ('path', '=like', 'website/static/src/snippets/s_social_media/000.scss'), # arbitrary, a unused css one that doesn't make the page fail when archived.
            ('bundle', '=', 'web.assets_frontend'),
        ])
        self.assertTrue(snippets)
        write_dates = snippets.mapped('write_date')
        snippets.write({'active': False})
        snippets.flush_recordset()
        self.assertNotEqual(write_dates, snippets.mapped('write_date'))

        page = self.url_open('/').text
        new_admin_assets_links = re.findall(r'(/web/assets/\d+/\w{7}/web.assets_frontend\..+)"/>', page)
        self.assertTrue(new_admin_assets_links)

        self.assertEqual(public_assets_links, admin_assets_links)
        self.assertNotEqual(new_admin_assets_links, admin_assets_links, "we expect a change since ir_assets were written")

        self.authenticate(None, None)
        page = self.url_open('/').text

        new_public_assets_links = re.findall(r'(/web/assets/\d+/\w{7}/web.assets_frontend\..+)"/>', page)
        self.assertEqual(new_admin_assets_links, new_public_assets_links, "caches should have been invalidated for public user too")

    def test_assets_do_not_set_session_cookie(self):
        """A visitor without cookie must get the website bundle without a session
        cookie, otherwise a CDN in front of Odoo cannot cache it."""
        html = self.url_open('/').text
        url = re.search(r'/web/assets/\d+/[^/"]+/web\.assets_frontend\.min\.css', html).group(0)
        self.opener = Opener(self)  # a new client, without the cookie set by the homepage
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('session_id', response.cookies)

    def test_palette_change_resets_preset_gradients(self):
        """Changing the color palette resets the colors of the presets: their
        gradients must be reset too, including the ones of the buttons and of the
        headings."""
        Assets = self.env['website.assets'].with_context(website_id=self.ref('base.default_website'))
        values_url = '/website/static/src/scss/options/user_values.scss'
        elements = ('bg', 'btn-primary', 'btn-secondary', 'headings', 'h2', 'h6')
        gradient_keys = [f'o-cc{cc}-{element}-gradient' for cc in (1, 5) for element in elements]
        gradient = 'linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)'

        def get_gradients():
            url = Assets._make_custom_asset_url(values_url, 'web.assets_frontend')
            content = Assets._get_content_from_url(url).decode()
            return [re.search(rf"'{key}': (.*),\n", content)[1] for key in gradient_keys]

        Assets.make_scss_customization(values_url, dict.fromkeys(gradient_keys, gradient))
        self.assertEqual(get_gradients(), [gradient] * len(gradient_keys))
        Assets.make_scss_customization(values_url, {'color-palettes-name': "'default-3'"})
        self.assertEqual(get_gradients(), ['null'] * len(gradient_keys))

    def test_headings_gradient(self):
        """Like a solid color, the gradient of the headings of a color preset is
        used by the levels which do not have their own color, and only in that
        preset."""
        website_id = self.ref('base.default_website')
        Assets = self.env['website.assets'].with_context(website_id=website_id)
        gradient = 'linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)'
        Assets.make_scss_customization('/website/static/src/scss/options/user_values.scss', {
            'o-cc1-headings-gradient': gradient,
            'o-cc1-h3-gradient': gradient,
        })
        Assets.make_scss_customization('/website/static/src/scss/options/colors/user_color_palette.scss', {
            'o-cc1-headings': '#F18099',
            'o-cc1-h2': '#FF0000',
            'o-cc1-h3': '#00FF00',
        })
        bundle = self.env['ir.qweb'].with_context(website_id=website_id)._get_asset_bundle(
            'web.assets_frontend', js=False, assets_params={'website_id': website_id},
        )
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors)

        def get_rule(selector):
            return re.search(rf'(?:^|[}}{{,]\s*){re.escape(selector)}:where\([^{{]*{{([^}}]*)}}', css, re.MULTILINE)[1]

        headings = ':is(h1, h2, h3, h4, h5, h6)'
        # The headings which are not in a preset are colored like the first one.
        for preset in ('', '.o_cc1 '):
            self.assertIn('--o-heading-gradient: linear-gradient', get_rule(f'{preset}{headings}'))
            self.assertIn('color: transparent', get_rule(f'{preset}{headings}'))
            self.assertIn('--o-heading-gradient: none', get_rule(f'{preset}:is(h2)'))
            self.assertIn('color: #FF0000', get_rule(f'{preset}:is(h2)'))
            # On a heading, the class defines the level (e.g. `<h1 class="h2">`).
            self.assertIn('color: #FF0000', get_rule(f'{preset}{headings}:is(.h2)'))
        # This allows to nest a preset without gradient in one which has a gradient.
        self.assertIn('--o-heading-gradient: none', get_rule(f'.o_cc5 {headings}'))
        # Outside of a preset, the gradient of a level has the same priority as its
        # solid color: it must come after it, otherwise it would not be visible.
        solid_rule = re.search(r'}\s*h3\b[^{}]*{\s*color: #00FF00', css)
        gradient_rule = re.search(r'[{}]\s*:is\(h3\):where\(', css)
        self.assertLess(solid_rule.start(), gradient_rule.start())
        # The gradient is not used where the solid color is not used (e.g. in a
        # card). The presets have the same priority: they must come after it.
        reset_rule = re.search(r'\.card-title,[^{}]*{\s*--o-heading-gradient: none', css)
        preset_rule = re.search(r'\.o_cc1 :is\(h1, h2, h3, h4, h5, h6\):where\(', css)
        self.assertLess(reset_rule.start(), preset_rule.start())

    def test_invalid_unlink(self):
        self.env['ir.attachment'].search([('url', '=like', '/web/assets/%')]).unlink()

        asset_bundle_xmlid = 'web.assets_frontend'
        website_default = self.env['website'].search([], limit=1)

        code = b"document.body.dataset.hello = 'world';"
        attach = self.env['ir.attachment'].create({
            'name': 'EditorExtension.css',
            'mimetype': 'text/css',
            'raw': code,
        })
        custom_url = '/_custom/web/content/%s/%s' % (attach.id, attach.name)
        attach.url = custom_url

        self.env['ir.asset'].create({
            'name': 'EditorExtension',
            'bundle': asset_bundle_xmlid,
            'path': custom_url,
            'website_id': website_default.id,
        })

        website_bundle = self.env['ir.qweb']._get_asset_bundle(asset_bundle_xmlid, assets_params={'website_id': website_default.id})
        self.assertIn(custom_url, [f['url'] for f in website_bundle.files])
        base_website_css_version = website_bundle.get_version('css')

        no_website_bundle = self.env['ir.qweb']._get_asset_bundle(asset_bundle_xmlid)
        self.assertNotIn(custom_url, [f['url'] for f in no_website_bundle.files])
        self.assertNotEqual(no_website_bundle.get_version('css'), base_website_css_version)

        website_attach = website_bundle.css()
        self.assertTrue(website_attach.exists())
        no_website_bundle.css()
        self.assertTrue(website_attach.exists(), 'attachment for website should still exist after generating attachment for no website')

    def test_binary_asset_neutral(self):
        # Verify that CSS contains link to binary asset
        css = self.url_open('/web/assets/_______/web.assets_frontend.min.css').text
        self.assertNotIn('''/web/static/src/libs/fontawesome/fonts/fontawesome-webfont.woff''', css, "Fonts should have been replaced")
        fontface = re.findall(
            r'''@font-face{font-family: 'Material Symbols Outlined';[^}]*'''
            r'''src: url\("/web/assets/\w{7}/web.material_symbols_outlined.min.woff2"\) format\('woff2'\), '''
            # The WOFF fallback is only there for wkhtmltopdf: it is not part
            # of any bundle, hence its plain static url.
            r'''url\('/web/static/src/libs/materialsymbols/material_symbols_backend.woff'\) format\('woff'\);''',
            css,
        )
        self.assertTrue(fontface, "Font should have been replaced")
        # Verify that links actually return expected binary
        font = self.url_open('/web/assets/_______/web.material_symbols_outlined.min.woff2')
        self.assertEqual('font/woff2', font.headers.get('Content-Type'), "Should be woff2")
        self.assertEqual(b'wOF2', font.content[:4])

        # Verify that links actually return expected binary for latest version
        old_version = 'aaaaaaa'  # dummy version unrelated to the actual one
        font = self.url_open(f'/web/assets/{old_version}/web.material_symbols_outlined.min.woff2')
        self.assertEqual('font/woff2', font.headers.get('Content-Type'), "Should be woff2")
        self.assertEqual(b'wOF2', font.content[:4])
        new_version = urlsplit(font.url).path.split("/assets/")[1].split("/")[0]
        self.assertNotEqual(old_version, new_version)
        with odoo.tools.mute_logger('odoo.addons.base.models.assetsbundle'):
            font = self.url_open('/web/assets/1/web.fontawsome.min.woff2')  # Non-existing asset (typo)
            self.assertEqual(font.status_code, 404)

    def test_binary_asset_website(self):
        # Make website 1's CSS distinct from base one
        website_id = self.ref('base.default_website')
        self.env['website.assets'].with_context(website_id=website_id).make_scss_customization(
            '/website/static/src/scss/options/colors/user_color_palette.scss',
            {"o-cc1-bg": "'400'"},
        )

        # Verify that CSS contains link to binary asset
        css = self.url_open(f'/web/assets/{website_id}/_______/web.assets_frontend.min.css').text
        self.assertNotIn('''/web/static/src/libs/fontawesome/fonts/fontawesome-webfont.woff''', css, "Fonts should have been replaced")
        fontface = re.findall(
            r'''@font-face{font-family: 'Material Symbols Outlined';[^}]*'''
            rf'''src: url\("/web/assets/{website_id}/\w{{7}}/web.material_symbols_outlined.min.woff2"\) format\('woff2'\), '''
            # The WOFF fallback is only there for wkhtmltopdf: it is not part
            # of any bundle, hence its plain static url.
            r'''url\('/web/static/src/libs/materialsymbols/material_symbols_backend.woff'\) format\('woff'\);''',
            css,
        )
        self.assertTrue(fontface, "Font should have been replaced")
        # Verify that links actually return expected binary
        font = self.url_open(f'/web/assets/{website_id}/_______/web.material_symbols_outlined.min.woff2')
        self.assertEqual('font/woff2', font.headers.get('Content-Type'), "Should be woff2")
        self.assertEqual(b'wOF2', font.content[:4])


@odoo.tests.tagged('-at_install', 'post_install')
class TestWebAssets(odoo.tests.HttpCase):
    def test_assets_url_validation(self):
        website_id = self.env['website'].search([], limit=1, order='id desc').id

        with odoo.tools.mute_logger('odoo.addons.web.controllers.binary'):
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/debug/hello/web.assets_frontend.css', allow_redirects=False).status_code,
                404,
                "unexpected direction extra",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/debug/web.assets_f_ontend.js', allow_redirects=False).status_code,
                404,
                "bundle name contains `_` and should be escaped wildcard",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.rtl.js', allow_redirects=False).status_code,
                404,
                "js cannot have `rtl` has extra",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.rtl.js', allow_redirects=False).status_code,
                404,
                "js cannot have `rtl` has extra",
            )
            self.assertEqual(
                self.url_open(f'/web/{website_id+1}/assets/debug/web.assets_frontend.css', allow_redirects=False).status_code,
                404,
                "website_id does not exist",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.aa.css', allow_redirects=False).status_code,
                404,
                "invalid direction",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/any/web.assets_frontend.min.rtl.css', allow_redirects=False).status_code,
                404,
                "min and direction inverted",
            )
            self.assertEqual(
                self.url_open(f'/web/assets/{website_id}/any/web.assets_frontend.js', allow_redirects=False).status_code,
                404,
                "missing min in non debug mode",
            )

        self.assertEqual(
            self.url_open('/web/assets/debug/web.assets_frontend.css', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open('/web/assets/debug/web.assets_frontend.js', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open('/web/assets/debug/web.assets_frontend.rtl.css', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.css', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.rtl.css', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/debug/web.assets_frontend.js', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/any/web.assets_frontend.rtl.min.css', allow_redirects=False).status_code,
            200,
        )

        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/any/web.assets_frontend.min.css', allow_redirects=False).status_code,
            200,
        )
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/any/web.assets_frontend.min.js', allow_redirects=False).status_code,
            200,
        )

        # redirect urls
        invalid_version = '1234567'
        self.assertEqual(
            self.url_open(f'/web/assets/{website_id}/{invalid_version}/web.assets_frontend.min.css', allow_redirects=False).headers['location'].split('/assets/')[1],
            self.env['ir.qweb']._get_asset_bundle('web.assets_frontend', assets_params={'website_id': website_id}).get_link('css').split('/assets/')[1],
        )

    def test_ensure_correct_website_asset(self):
        # when searching for an attachment, if the unique a wildcard, we want to ensute that we don't match a website one when seraching a no website one.
        # this test should also wheck that the clean_attachement does not erase a website_attachement after generating a base attachment
        website_id = self.env['website'].search([], limit=1, order='id asc').id
        unique = self.env['ir.qweb']._get_asset_bundle('web.assets_frontend').get_version('js')
        base_url = self.env['ir.asset']._get_asset_bundle_url('web.assets_frontend.min.js', '%', {})
        base_url_versioned = self.env['ir.asset']._get_asset_bundle_url('web.assets_frontend.min.js', unique, {})
        website_url = self.env['ir.asset']._get_asset_bundle_url('web.assets_frontend.min.js', '%', {'website_id': website_id})
        # we expect the unique to be the same in this case, but there is no garantee
        website_url_versioned = self.env['ir.asset']._get_asset_bundle_url('web.assets_frontend.min.js', unique, {'website_id': website_id})

        self.env['ir.attachment'].search([('url', '=like', '%web.assets_frontend.min.js')]).unlink()

        # generate website assets
        self.assertEqual(self.url_open(website_url, allow_redirects=False).status_code, 200)
        self.assertEqual(
            self.env['ir.attachment'].search([('url', '=like', '%web.assets_frontend.min.js')]).mapped('url'),
            [website_url_versioned],
            'Only the website asset is expected to be present',
        )

        # generate base assets
        with self.assertLogs() as logs:
            self.assertEqual(self.url_open(base_url, allow_redirects=False).status_code, 200)
        self.assertEqual(
            f'Found a similar attachment for /web/assets/{unique}/web.assets_frontend.min.js, copying from /web/assets/{website_id}/{unique}/web.assets_frontend.min.js',
            logs.records[0].message,
            'The attachment was expected to be linked to an existing one')
        self.assertEqual(
            self.env['ir.attachment'].search([('url', '=like', '%web.assets_frontend.min.js')]).mapped('url'),
            [base_url_versioned, website_url_versioned],
            'base asset is expected to be present',
        )
