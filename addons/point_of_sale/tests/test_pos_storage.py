# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
from odoo.tests import HttpCase


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageFiles(HttpCase):

    def test_serves_the_sqlite_library(self):
        """ Served without a session, with the type and the policy a module worker needs """
        for name, mimetype in (('index.mjs', 'text/javascript'), ('sqlite3.wasm', 'application/wasm')):
            with self.subTest(name=name):
                response = self.url_open(f'/pos/storage/lib/{name}', allow_redirects=False)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['Content-Type'].split(';')[0], mimetype)
                self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
                self.assertIn("'wasm-unsafe-eval'", response.headers['Content-Security-Policy'])
                self.assertTrue(response.content)

    def test_revalidates_with_etag(self):
        response = self.url_open('/pos/storage/lib/index.mjs')
        self.assertIn('no-cache', response.headers['Cache-Control'])
        etag = response.headers['ETag']
        response = self.url_open('/pos/storage/lib/index.mjs', headers={'If-None-Match': etag})
        self.assertEqual(response.status_code, 304)

    def test_serves_nothing_else(self):
        for path in (
            'lib/LICENSE.md',  # in the folder, but not in its list
            'lib/sqlite3.mjs',
            'worker/db_worker.js',  # matches the pattern, but does not exist yet
            'worker/engine.mjs',  # not a .js file
            'worker/Engine.js',
            'worker/..%2Fengine.js',  # out of the folder
            'protocol/..%2F..%2F..%2F..%2F..%2F__manifest__.py',
            'static/engine.js',  # not a known folder
            'lib',
        ):
            with self.subTest(path=path):
                response = self.url_open(f'/pos/storage/{path}', allow_redirects=False)
                self.assertEqual(response.status_code, 404)
