# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import time
import unittest

import odoo
import odoo.tests

from odoo.addons.base.models import assetsbundle
from odoo.tests.common import HttpCase
from odoo.modules.module import get_manifest
from odoo.tools import mute_logger

from unittest.mock import patch

_logger = logging.getLogger(__name__)


@odoo.tests.tagged('post_install', '-at_install')
class TestFrontendAssets(odoo.tests.TransactionCase):

    def test_frontend_lazy_excludes_minimal_js(self):
        def js_files(bundle):
            return {
                path for path, *_ in self.env['ir.asset']._get_asset_paths(bundle, {})
                if path.endswith('.js')
            }

        minimal = js_files('web.assets_frontend_minimal')
        lazy = js_files('web.assets_frontend_lazy')
        self.assertFalse(
            minimal & lazy,
            "These files are already included in web.assets_frontend_minimal. Remove them from web.assets_frontend_lazy.",
        )

class TestAssetsGenerateTimeCommon(odoo.tests.TransactionCase):

    def generate_bundles(self, unlink=True):
        if unlink:
            self.env['ir.attachment'].search([('url', '=like', '/web/assets/%')]).unlink()  # delete existing attachement
        installed_module_names = self.env['ir.module.module'].search([('state', '=', 'installed')]).mapped('name')
        bundles = {
            key
            for module in installed_module_names
            for key in get_manifest(module).get('assets', [])
        }

        for bundle_name in bundles:
            with mute_logger('odoo.addons.base.models.assetsbundle'):
                for assets_type in 'css', 'js':
                    try:
                        start_t = time.time()
                        css = assets_type == 'css'
                        js = assets_type == 'js'
                        bundle = self.env['ir.qweb']._get_asset_bundle(bundle_name, css=css, js=js)
                        if assets_type == 'css' and bundle.stylesheets:
                            bundle.css()
                        if assets_type == 'js' and bundle.javascripts:
                            bundle.js()
                        yield (f'{bundle_name}.{assets_type}', time.time() - start_t)
                    except ValueError:
                        _logger.info('Error detected while generating bundle %r %s', bundle_name, assets_type)


@odoo.tests.tagged('post_install', '-at_install', 'assets_bundle')
class TestLogsAssetsGenerateTime(TestAssetsGenerateTimeCommon):

    def test_logs_assets_generate_time(self):
        """
        The purpose of this test is to monitor the time of assets bundle generation.
        This is not meant to test the generation failure, hence the try/except and the mute logger.
        """
        for bundle, duration in list(self.generate_bundles()):
            _logger.info('Bundle %r generated in %.2fs', bundle, duration)

    def test_logs_assets_check_time(self):
        """
        The purpose of this test is to monitor the time of assets bundle generation.
        This is not meant to test the generation failure, hence the try/except and the mute logger.
        """
        start = time.time()
        for bundle, duration in self.generate_bundles(False):
            _logger.info('Bundle %r checked in %.2fs', bundle, duration)
        duration = time.time() - start
        _logger.info('All bundle checked in %.2fs', duration)


@odoo.tests.tagged('post_install', '-at_install', '-standard', 'test_assets')
class TestPregenerateTime(HttpCase):

    def test_logs_pregenerate_time(self):
        self.env['ir.qweb']._pregenerate_assets_bundles()
        start = time.time()
        self.env.transaction.clear()
        with self.profile(collectors=['sql', odoo.tools.profiler.PeriodicCollector(interval=0.01)], disable_gc=True):
            self.env['ir.qweb']._pregenerate_assets_bundles()
        duration = time.time() - start
        _logger.info('All bundle checked in %.2fs', duration)

@odoo.tests.tagged('post_install', '-at_install', '-standard', 'assets_bundle')
class TestAssetsGenerateTime(TestAssetsGenerateTimeCommon):
    """
    This test is meant to be run nightly to ensure bundle generation does not exceed
    a low threshold
    """

    def test_assets_generate_time(self):
        thresholds = {
            'project.webclient.js': 2.5,
            'point_of_sale.pos_assets_backend.js': 2.5,
            'web.assets_backend.js': 2.5,
        }
        for bundle, duration in self.generate_bundles():
            threshold = thresholds.get(bundle, 2)
            self.assertLess(duration, threshold, "Bundle %r took more than %s sec" % (bundle, threshold))

@odoo.tests.tagged('post_install', '-at_install')
class TestLoad(HttpCase):
    def test_assets_already_exists(self):
        self.authenticate('admin', 'admin')
        # TODO xdo adapt this test. url open won't generate attachment anymore even if not pregenerated
        _save_attachment = odoo.addons.base.models.assetsbundle.AssetsBundle.save_attachment

        def save_attachment(bundle, extension, content):
            attachment = _save_attachment(bundle, extension, content)
            message = f"Trying to save an attachement for {bundle.name} when it should already exist: {attachment.url}"
            _logger.error(message)
            return attachment

        with patch('odoo.addons.base.models.assetsbundle.AssetsBundle.save_attachment', save_attachment):
            self.url_open('/odoo').raise_for_status()
            self.url_open('/').raise_for_status()


@odoo.tests.tagged('post_install', '-at_install')
class TestWebAssetsCursors(HttpCase):
    """
    This tests class tests the specificities of the route /web/assets regarding used connections.

    The route is almost always read-only, except when the bundle is missing/outdated.
    To avoid retrying in all cases on the first request after an update/change, the route
    uses a cursor to check if the bundle is up-to-date, then opens a new cursor to generate
    the bundle if needed.

    This optimization is only possible because the route has a simple flow: check, generate, return.
    No other operation is done on the database in between.
    We don't want to open another cursor to generate the bundle if the check is done with a read/write
    cursor, if we don't have a replica.
    """
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundle_name = 'web.assets_frontend'
        cls.bundle_version = cls.env['ir.qweb']._get_asset_bundle(cls.bundle_name).get_version('css')

    def setUp(self):
        super().setUp()
        self.env['ir.attachment'].search([('url', '=like', '/web/assets/%')]).unlink()
        self.bundle_name = 'web.assets_frontend'

    def _get_generate_cursors_readwriteness(self):
        """
        This method returns the list cursors read-writness used to generate the bundle
        :returns: [('ro|rw', '(ro_requested|rw_requested)')]
        """
        cursors = []
        original_cursor = self.env.registry.cursor

        def cursor(readonly=False):
            cursor = original_cursor(readonly=readonly)
            cursors.append(('ro' if cursor.readonly else 'rw', '(ro_requested)' if readonly else '(rw_requested)'))
            return cursor

        with patch.object(self.env.registry, 'cursor', cursor):
            response = self.url_open(f'/web/assets/{self.bundle_version}/{self.bundle_name}.min.css', allow_redirects=False)
            self.assertEqual(response.status_code, 200)

        return cursors

    def test_web_binary_keep_cursor_ro(self):
        """
        With replica, will need two cursors for generation, then a read-only cursor for all other call
        """
        self.assertEqual(
            self._get_generate_cursors_readwriteness(),
            [
                ('ro', '(ro_requested)'),
                ('rw', '(rw_requested)'),
            ],
            'A ro and rw cursor should be used to generate assets without replica when cold',
        )

        self.assertEqual(
            self._get_generate_cursors_readwriteness(),
            [
                ('ro', '(ro_requested)'),
            ],
            'Only one readonly cursor should be used to generate assets wit replica when warm',
        )

    def test_web_binary_keep_cursor_rw(self):
        self.set_registry_readonly_mode(False)
        self.assertEqual(
            self._get_generate_cursors_readwriteness(),
            [
                ('rw', '(ro_requested)'),
            ],
            'Only one readwrite cursor should be used to generate assets without replica',
        )

    def test_web_binary_streams_generated_asset_from_rw_cursor(self):
        """
        When a readonly asset request has to generate a fresh bundle, the response should
        not reread that freshly created attachment from the readonly cursor.
        """
        generated_attachment_ids = set()
        original_save_attachment = odoo.addons.base.models.assetsbundle.AssetsBundle.save_attachment
        original_get_stream_from = odoo.addons.base.models.ir_binary.IrBinary._get_stream_from

        def save_attachment(bundle, extension, content):
            attachment = original_save_attachment(bundle, extension, content)
            generated_attachment_ids.update(attachment.ids)
            return attachment

        def get_stream_from(binary, record, *args, **kwargs):
            if (
                binary.env.cr.readonly
                and record._name == 'ir.attachment'
                and record.id in generated_attachment_ids
            ):
                raise AssertionError("Freshly generated assets should not be streamed from a readonly cursor")
            return original_get_stream_from(binary, record, *args, **kwargs)

        with patch('odoo.addons.base.models.assetsbundle.AssetsBundle.save_attachment', autospec=True, side_effect=save_attachment):
            with patch('odoo.addons.base.models.ir_binary.IrBinary._get_stream_from', autospec=True, side_effect=get_stream_from):
                response = self.url_open(f'/web/assets/{self.bundle_version}/{self.bundle_name}.min.css', allow_redirects=False)
                self.assertEqual(response.status_code, 200)


@odoo.tests.tagged('post_install', '-at_install')
@unittest.skipUnless(assetsbundle.brotli, "requires the brotli package")
class TestWebAssetsBrotli(HttpCase):

    def setUp(self):
        super().setUp()
        self.env['ir.attachment'].search([('url', '=like', '/web/assets/%')]).unlink()
        self.bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_frontend_minimal', css=False, js=True)
        self.url = self.bundle.get_link('js')

    def _brotli_attachments(self):
        return self.env['ir.attachment'].search([
            ('url', '=like', self.bundle.get_asset_url(extension='min.js') + '.br'),
        ])

    def test_brotli_copy_served_when_accepted(self):
        plain = self.url_open(self.url, headers={'Accept-Encoding': 'gzip'})
        self.assertEqual(plain.status_code, 200)
        self.assertNotIn('Content-Encoding', plain.headers)
        self.assertIn('Accept-Encoding', plain.headers['Vary'])
        self.assertEqual(len(self._brotli_attachments()), 1, "the brotli copy is stored with the bundle")

        compressed = self.url_open(self.url, headers={'Accept-Encoding': 'gzip, deflate, br'})
        self.assertEqual(compressed.status_code, 200)
        self.assertEqual(compressed.headers['Content-Encoding'], 'br')
        self.assertIn('Accept-Encoding', compressed.headers['Vary'])
        self.assertEqual(compressed.headers['Content-Type'], plain.headers['Content-Type'])
        self.assertLess(int(compressed.headers['Content-Length']), int(plain.headers['Content-Length']))
        self.assertEqual(compressed.content, plain.content, "the brotli copy decodes to the bundle")

    def test_brotli_refused(self):
        self.url_open(self.url).raise_for_status()  # generate the bundle
        response = self.url_open(self.url, headers={'Accept-Encoding': 'br;q=0, gzip'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Content-Encoding', response.headers)

    def test_brotli_copy_not_delegated_to_proxy(self):
        """With x_sendfile, the proxy serves the file of the attachment without
        the Content-Encoding header of Odoo: the brotli copy must be served by
        Odoo itself."""
        self.url_open(self.url).raise_for_status()  # generate the bundle
        with patch.object(odoo.tools.config, 'options', {**odoo.tools.config.options, 'x_sendfile': True}):
            plain = self.url_open(self.url, headers={'Accept-Encoding': 'gzip'})
            compressed = self.url_open(self.url, headers={'Accept-Encoding': 'br'})
        self.assertIn('X-Accel-Redirect', plain.headers)
        self.assertNotIn('X-Accel-Redirect', compressed.headers)
        self.assertEqual(compressed.headers['Content-Encoding'], 'br')
        self.assertTrue(compressed.content)

    def test_brotli_copy_not_served_directly(self):
        self.url_open(self.url).raise_for_status()  # generate the bundle
        response = self.url_open(self.url + '.br', headers={'Accept-Encoding': 'br'})
        self.assertEqual(response.status_code, 404)

    def test_brotli_copy_replaced_with_bundle(self):
        self.bundle.js()
        old_url = self._brotli_attachments().url
        with patch.object(type(self.bundle), 'get_version', return_value='1234567'):
            self.bundle.save_attachment('min.js', 'console.log("new version");')
        brotli_attachments = self._brotli_attachments()
        self.assertEqual(len(brotli_attachments), 1, "the brotli copy of the old version is deleted")
        self.assertNotEqual(brotli_attachments.url, old_url)
        self.assertEqual(
            assetsbundle.brotli.decompress(brotli_attachments.raw),
            b'console.log("new version");',
        )

    def test_no_brotli_copy_for_debug_assets(self):
        self.url_open(self.url.replace(self.url.split('/')[-2], 'debug').replace('.min.js', '.js')).raise_for_status()
        self.assertFalse(self.env['ir.attachment'].search([('url', '=like', '/web/assets/%.br')]))
