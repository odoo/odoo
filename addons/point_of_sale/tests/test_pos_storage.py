# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
from odoo.tests import HttpCase


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageFiles(HttpCase):

    def test_serves_the_storage_files(self):
        """ Served without a session, with the type and the policy a module worker needs """
        for path, mimetype in (
            ('lib/index.mjs', 'text/javascript'),
            ('lib/sqlite3.wasm', 'application/wasm'),
            ('worker/db_worker.js', 'text/javascript'),
            ('protocol/endpoint.js', 'text/javascript'),
        ):
            with self.subTest(path=path):
                response = self.url_open(f'/pos/storage/{path}', allow_redirects=False)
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
            'worker/missing.js',  # matches the pattern, but does not exist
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


WORKER_TEST_JS = """
// Speaks the protocol of storage_next/protocol/ by hand: /web/login does not load the PoS
const DB = "pos_storage_test";
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
// Starts a storage worker and resolves with its first event
const start = (query) =>
    new Promise((resolve) => {
        const worker = new Worker(`/pos/storage/worker/db_worker.js?${query}`, { type: "module" });
        worker.onmessage = (event) => resolve({ worker, message: event.data });
        worker.onerror = (event) =>
            resolve({ worker, message: { type: "worker_error", message: event.message } });
    });
// Sends a request and resolves with its reply
let nextId = 1;
const request = (worker, op) =>
    new Promise((resolve) => {
        const id = nextId++;
        worker.addEventListener("message", (event) => {
            if (event.data.type === "res" && event.data.id === id) {
                resolve(event.data);
            }
        });
        worker.postMessage({ type: "req", id, op, data: {} });
    });
const workers = [];
const expectEvent = async (query, op, code) => {
    const { worker, message } = await start(query);
    workers.push(worker);
    check(
        message.type === "evt" && message.op === op && (!code || message.data.error.code === code),
        `${query}: expected ${op} ${code || ""}, got ${JSON.stringify(message)}`
    );
    return { worker, message };
};

(async () => {
    const first = await expectEvent(`db=${DB}&config=1`, "ready");
    const version = first.message.data.sqliteVersion;
    check(/^3\\.\\d+\\.\\d+$/.test(version), `version: ${version}`);

    // Requests: the database answers
    const status = await request(first.worker, "status");
    check(status.ok, `status: ${JSON.stringify(status)}`);
    check(status.data.sqliteVersion === version, `status version: ${status.data.sqliteVersion}`);
    check(status.data.directory === `.pos-storage/${DB}/1`, `directory: ${status.data.directory}`);
    check(status.data.files.includes("/pos.sqlite3"), `files: ${status.data.files}`);
    const unknown = await request(first.worker, "missing");
    check(!unknown.ok && unknown.error.code === "unknown_op", `unknown: ${JSON.stringify(unknown)}`);

    // Same register in a second tab: refused, and the first one keeps its database
    await expectEvent(`db=${DB}&config=1`, "failed", "already_open");
    check((await request(first.worker, "status")).ok, "the first tab lost its database");
    // Another register, or the same register in another Odoo database: its own database
    await expectEvent(`db=${DB}&config=2`, "ready");
    await expectEvent(`db=${DB}_other&config=1`, "ready");

    await expectEvent(`db=..&config=1`, "failed", "bad_request");
    await expectEvent(`db=${DB}&config=a/b`, "failed", "bad_request");
    await expectEvent(`config=1`, "failed", "bad_request");

    // The pool of the register is on OPFS
    const root = await navigator.storage.getDirectory();
    const pools = await root.getDirectoryHandle(".pos-storage");
    const pool = await (await pools.getDirectoryHandle(DB)).getDirectoryHandle("1");
    let files = 0;
    for await (const _entry of pool.values()) {
        files++;
    }
    check(files > 0, "no file in the OPFS pool of the register");

    // Once the first tab is closed, the register opens again, with the same database
    first.worker.terminate();
    let reopened;
    for (let attempt = 0; attempt < 20; attempt++) {
        reopened = await start(`db=${DB}&config=1`);
        workers.push(reopened.worker);
        if (reopened.message.data?.error?.code !== "already_open") {
            break;
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    check(reopened.message.op === "ready", `reopen: ${JSON.stringify(reopened.message)}`);

    workers.forEach((worker) => worker.terminate());
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageWorker(HttpCase):

    def test_worker_opens_the_register_database(self):
        """ The real worker, SQLite Wasm and OPFS in the browser, without any PoS session """
        self.browser_js('/web/login', WORKER_TEST_JS)
