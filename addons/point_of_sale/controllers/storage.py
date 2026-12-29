# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import http
from odoo.http import request
from odoo.http.stream import Stream

# Files of the local storage of the PoS, served under /pos/storage/ (see
# static/src/app/storage_next/README.md). They cannot be bundled: the SQLite bindings find
# sqlite3.wasm through import.meta.url. Being under /pos/, they are cached by the PoS service
# worker, so the storage worker also starts offline.
STORAGE_FOLDERS = {
    # folder: (addon path, allowed file names; None: any name matching STORAGE_FILE_NAME)
    'lib': ('point_of_sale/static/lib/sqlite-wasm', {'index.mjs', 'sqlite3.wasm'}),
    'worker': ('point_of_sale/static/src/app/storage_next/worker', None),
    'protocol': ('point_of_sale/static/src/app/storage_next/protocol', None),
    'check': ('point_of_sale/static/src/app/storage_next/check', None),
    # The text the worker indexes is normalized as the page normalizes it: the same file
    'web': ('web/static/src/core/l10n/utils', {'normalize.js'}),
}
STORAGE_FILE_NAME = re.compile(r'[a-z_]+\.js')
STORAGE_MIMETYPES = {
    # Set explicitly: a module served without a JavaScript type is refused by the browser,
    # and the mimetypes of the system do not always know .mjs
    '.js': 'text/javascript',
    '.mjs': 'text/javascript',
    '.wasm': 'application/wasm',
}
# For a worker, the policy of its own script applies: it imports its modules and fetches
# sqlite3.wasm from this server, then compiles it
STORAGE_CSP = "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'"


# Every file served under /pos/storage/, by folder: what the PoS service worker keeps for the
# worker to start offline, from the first load of a register on. Written out rather than
# listed from the disk; a test checks that it matches the files the route serves.
STORAGE_FILES = [
    'lib/index.mjs',
    'lib/sqlite3.wasm',
    'worker/catalog.js',
    'worker/db_worker.js',
    'worker/download.js',
    'worker/records.js',
    'worker/schema.js',
    'worker/search.js',
    'worker/server.js',
    'worker/sqlite.js',
    'protocol/catalog.js',
    'protocol/columns.js',
    'protocol/endpoint.js',
    'protocol/errors.js',
    'check/check.js',
    'web/normalize.js',
]


def get_storage_files():
    """ URLs of the files served under /pos/storage/ (see STORAGE_FILES) """
    return [f'/pos/storage/{name}' for name in STORAGE_FILES]


class PosStorageController(http.Controller):

    # Public: these files are already public under /point_of_sale/static/. A login redirect
    # would be cached by the service worker in place of the file, and break the PoS offline.
    @http.route('/pos/storage/check', type='http', auth='public', replica=True)
    def pos_storage_check(self):
        """ Diagnostic page: can this browser run the local storage of the PoS? Everything runs
        in the browser of the device, nothing is read from the server: no session needed, e.g.
        to check a device before installing a register. """
        return request.render('point_of_sale.storage_check')

    @http.route('/pos/storage/<any(lib,worker,protocol,check,web):folder>/<string:name>', type='http', auth='public', replica=True)
    def pos_storage_file(self, folder, name, **kwargs):
        """ A file of the local storage, from the fixed list of STORAGE_FOLDERS """
        # kwargs: the parameters of the URL, e.g. db_worker.js?db=<db>&config=<id>, read by the
        # worker itself. Accepted here, otherwise Odoo logs a warning on every load.
        addon_path, names = STORAGE_FOLDERS[folder]
        allowed = name in names if names is not None else STORAGE_FILE_NAME.fullmatch(name)
        if not allowed:
            raise request.not_found()
        try:
            stream = Stream.from_path(f'{addon_path}/{name}')
        except FileNotFoundError:
            raise request.not_found()
        stream.mimetype = STORAGE_MIMETYPES[name[name.rindex('.'):]]
        # Revalidated on each load (ETag): a new version of the file is never missed
        stream.max_age = 0
        return stream.get_response(content_security_policy=STORAGE_CSP)
