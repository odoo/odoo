# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
from odoo.tests import HttpCase

from odoo.addons.point_of_sale.controllers.storage import (
    STORAGE_FILE_NAME,
    STORAGE_FILES,
    STORAGE_FOLDERS,
    get_storage_files,
)
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageFiles(HttpCase):

    def test_serves_the_storage_files(self):
        """ Served without a session, with the type and the policy a module worker needs """
        for path, mimetype in (
            ('lib/index.mjs', 'text/javascript'),
            ('lib/sqlite3.wasm', 'application/wasm'),
            ('worker/db_worker.js', 'text/javascript'),
            ('protocol/endpoint.js', 'text/javascript'),
            ('check/check.js', 'text/javascript'),
        ):
            with self.subTest(path=path):
                response = self.url_open(f'/pos/storage/{path}', allow_redirects=False)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['Content-Type'].split(';')[0], mimetype)
                self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
                self.assertIn("'wasm-unsafe-eval'", response.headers['Content-Security-Policy'])
                self.assertTrue(response.content)

    def test_storage_files_written_out(self):
        """ STORAGE_FILES is every file the route serves: a file added to a folder of the
        storage must be added to it too, or it would be missing offline """
        served = set()
        for folder, (addon_path, names) in STORAGE_FOLDERS.items():
            if names is None:
                addon = addon_path.split('/')[0]
                paths = self.env['ir.asset']._get_paths(f'{addon_path}/*.js', [addon])
                names = {path.rpartition('/')[2] for path, *_ in paths}
                names = {name for name in names if STORAGE_FILE_NAME.fullmatch(name)}
            served.update(f'{folder}/{name}' for name in names)
        self.assertEqual(set(STORAGE_FILES), served)

    def test_check_page(self):
        """ The diagnostic page, without any session: it loads its module, not a bundle """
        response = self.url_open('/pos/storage/check', allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertIn('src="/pos/storage/check/check.js"', response.text)
        self.assertNotIn('/web/assets/', response.text)

    def test_storage_files(self):
        """ What the service worker keeps: what the route serves, and nothing else """
        files = get_storage_files()
        for url in (
            '/pos/storage/lib/index.mjs',
            '/pos/storage/lib/sqlite3.wasm',
            '/pos/storage/worker/db_worker.js',
            '/pos/storage/worker/schema.js',
            '/pos/storage/protocol/endpoint.js',
        ):
            self.assertIn(url, files)
        self.assertNotIn('/pos/storage/lib/LICENSE.md', files)
        for url in files:
            with self.subTest(url=url):
                self.assertEqual(self.url_open(url, allow_redirects=False).status_code, 200)

    def test_parameters_of_the_url(self):
        """ The worker is loaded with ?db=&config=: served, and no warning in the server log """
        with self.assertNoLogs('odoo.http', level='WARNING'):
            response = self.url_open('/pos/storage/lib/index.mjs?db=pos&config=1', allow_redirects=False)
        self.assertEqual(response.status_code, 200)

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
    check(status.data.schemaVersion >= 1, `schema version: ${status.data.schemaVersion}`);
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

    def test_worker_sync_models(self):
        """ The tables of Odoo models, built from their fields, all or nothing """
        self.browser_js('/web/login', SYNC_MODELS_JS)


SCHEMA_TEST_JS = """
// worker/schema.js on a real SQLite, in memory: no worker, no OPFS
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
const expectError = (fn, code) => {
    try {
        fn();
    } catch (error) {
        check(error.code === code, `expected ${code}, got ${error.code}: ${error.message}`);
        return;
    }
    throw new Error(`expected ${code}, nothing thrown`);
};

(async () => {
    const { default: sqlite3InitModule } = await import("/pos/storage/lib/index.mjs");
    const { prepareSchema, syncModelTable, SCHEMA_VERSION } = await import(
        "/pos/storage/worker/schema.js"
    );
    const sqlite3 = await sqlite3InitModule();
    const db = new sqlite3.oo1.DB(":memory:");
    const tables = () =>
        db.selectValues("SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name");
    const columns = (table) => db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);

    // A new database gets the current shape
    let result = prepareSchema(db);
    check(result.reset && result.previousVersion === 0, `new: ${JSON.stringify(result)}`);
    check(db.selectValue("PRAGMA user_version") === SCHEMA_VERSION, "version not written");
    check(tables().join() === "meta", `tables: ${tables()}`);
    // Opened again: nothing changes
    db.exec("INSERT INTO meta VALUES ('cursor', '42')");
    check(!prepareSchema(db).reset, "reset at the same version");
    check(db.selectValue("SELECT value FROM meta") === "42", "data lost at the same version");

    // The table of a model follows its fields
    result = syncModelTable(db, {
        name: "product.product",
        key: "id",
        fields: {
            id: { type: "integer" },
            name: { type: "char" },
            list_price: { type: "float" },
            taxes_id: { type: "many2many" },
        },
    });
    check(result.created && result.table === "product_product", `create: ${JSON.stringify(result)}`);
    check(columns("product_product").join() === "id,name,list_price,taxes_id",
        `columns: ${columns("product_product")}`);
    db.exec("INSERT INTO product_product VALUES (12, 'Apple', 1.5, '[3,7]')");
    // A field added by a module: its column is added, the rows are kept
    result = syncModelTable(db, {
        name: "product.product",
        key: "id",
        fields: { id: { type: "integer" }, name: { type: "char" }, x_color: { type: "char" } },
    });
    check(!result.created && result.added.join() === "x_color", `add: ${JSON.stringify(result)}`);
    check(columns("product_product").join() === "id,name,list_price,taxes_id,x_color",
        `columns kept: ${columns("product_product")}`);
    check(JSON.parse(db.selectValue("SELECT taxes_id FROM product_product")).join() === "3,7",
        "list of ids not kept");
    // The records created by the register are keyed by uuid
    syncModelTable(db, { name: "pos.order", key: "uuid", fields: { uuid: { type: "char" } } });
    check(columns("pos_order").join() === "uuid", `pos_order: ${columns("pos_order")}`);

    // Names are written into the SQL: only plain names
    const field = (name) => ({ name: "res.partner", key: "id", fields: { [name]: { type: "char" } } });
    expectError(() => syncModelTable(db, field('name" TEXT); DROP TABLE meta; --')), "bad_request");
    expectError(() => syncModelTable(db, { name: "res partner", key: "id", fields: {} }), "bad_request");
    expectError(() => syncModelTable(db, { name: "res.partner", key: "name", fields: {} }), "bad_request");
    check(tables().includes("meta"), "meta dropped");

    // Another version (older or newer): everything is dropped and created again
    result = prepareSchema(db, { version: SCHEMA_VERSION + 1, tables: ["CREATE TABLE meta2 (key TEXT)"] });
    check(result.reset && result.previousVersion === SCHEMA_VERSION, `bump: ${JSON.stringify(result)}`);
    check(tables().join() === "meta2", `tables after bump: ${tables()}`);
    result = prepareSchema(db);
    check(result.reset && tables().join() === "meta", `back: ${tables()}`);

    // A failed reset leaves the database as it was, version included
    let failed = false;
    try {
        prepareSchema(db, { version: 99, tables: ["CREATE TABLE ok (a)", "CREATE TABLE broken ("] });
    } catch {
        failed = true;
    }
    check(failed, "a broken table did not fail");
    check(db.selectValue("PRAGMA user_version") === SCHEMA_VERSION, "version changed by a failure");
    check(tables().join() === "meta", `tables after a failure: ${tables()}`);

    // Data still to send: no reset
    expectError(
        () => prepareSchema(db, { version: 99, hasPendingData: () => true }),
        "pending_data"
    );
    check(tables().join() === "meta", "reset with pending data");

    db.close();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageSchema(HttpCase):

    def test_schema(self):
        """ worker/schema.js with a real SQLite: versions, and tables that follow the fields """
        self.browser_js('/web/login', SCHEMA_TEST_JS)


POS_STORAGE_JS = """
(async () => {
    // The PoS sets window.posmodel once loaded
    for (let wait = 0; !window.posmodel; wait += 100) {
        if (wait > 30000) {
            throw new Error("the PoS did not load");
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    const storage = await posmodel.data.storage;
    if (%(engine)r === "legacy") {
        if (storage !== undefined) {
            throw new Error("a storage worker was started in legacy mode");
        }
        console.log("test successful");
        return;
    }
    if (!storage) {
        throw new Error("the storage of the register did not start");
    }
    // The page side and the real worker, in the PoS
    // The tables of the orders, built from the real fields of the models
    const prepared = await posmodel.data.storageTables;
    if (!prepared) {
        throw new Error("the tables of the orders were not prepared");
    }
    const status = await storage.request("status");
    const tables = status.tables;
    for (const table of ["pos_order", "pos_order_line", "pos_payment", "product_attribute_custom_value", "pos_prep_order", "pos_prep_line"]) {
        if (!tables[table] || !tables[table].includes("__ui_state")) {
            throw new Error(`table ${table}: ${tables[table]}`);
        }
    }
    if (!tables.pos_order.includes("amount_total") || !tables.pos_order_line.includes("qty")) {
        throw new Error(`columns: ${tables.pos_order} / ${tables.pos_order_line}`);
    }
    const directory = `.pos-storage/${odoo.info.db}/${odoo.pos_config_id}`;
    if (status.directory !== directory || status.schemaVersion !== storage.info.schema.version) {
        throw new Error(`status: ${JSON.stringify(status)}, info: ${JSON.stringify(storage.info)}`);
    }

    // First load of the register: the page is not controlled by the service worker yet, the
    // files of the worker are kept all the same, for it to start offline from now on
    const worker = `/pos/storage/worker/db_worker.js?db=${odoo.info.db}&config=${odoo.pos_config_id}`;
    const expected = odoo.storage_files.map((url) => (url.endsWith("/db_worker.js") ? worker : url));
    let missing;
    for (let wait = 0; wait <= 20000; wait += 200) {
        const cache = await caches.open("odoo-pos-cache");
        const kept = (await cache.keys()).map((request) => {
            const url = new URL(request.url);
            return url.pathname + url.search;
        });
        missing = expected.filter((url) => !kept.includes(url));
        if (!missing.length) {
            break;
        }
        await new Promise((resolve) => setTimeout(resolve, 200));
    }
    if (navigator.serviceWorker.controller || missing.length || expected.length < 7) {
        throw new Error(`controlled: ${!!navigator.serviceWorker.controller}, not kept: ${missing}`);
    }
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageInPos(TestPointOfSaleHttpCommon):

    def _open_pos(self, engine):
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', engine)
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.browser_js(
            f'/pos/ui/{self.main_pos_config.id}',
            POS_STORAGE_JS % {'engine': engine},
            login='pos_user',
        )

    def test_new_engine_starts_the_storage(self):
        """ In "new" mode, the PoS starts the storage worker of its register """
        self._open_pos('new')

    def test_legacy_engine_starts_no_storage(self):
        self._open_pos('legacy')


CHECK_WORKER_JS = """
// The worker in check mode: its own test pool, never the database of a register
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
const start = (query) =>
    new Promise((resolve) => {
        const worker = new Worker(`/pos/storage/worker/db_worker.js?${query}`, { type: "module" });
        worker.onmessage = (event) => resolve({ worker, message: event.data });
    });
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

(async () => {
    const register = await start("db=pos_check_mode&config=1");
    check(register.message.op === "ready", `register: ${JSON.stringify(register.message)}`);
    check(!(await request(register.worker, "selftest")).ok, "selftest outside of check mode");

    const tester = await start("check=1");
    check(tester.message.op === "ready", `check mode: ${JSON.stringify(tester.message)}`);
    const status = await request(tester.worker, "status");
    check(status.data.directory === ".pos-storage-check", `directory: ${status.data.directory}`);
    const selftest = await request(tester.worker, "selftest");
    check(selftest.ok && selftest.data.rows === 1000, `selftest: ${JSON.stringify(selftest)}`);
    // The register beside it still has its database
    check((await request(register.worker, "status")).data.directory === ".pos-storage/pos_check_mode/1",
        "the register lost its database");

    register.worker.terminate();
    tester.worker.terminate();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


CHECK_PAGE_JS = """
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
    for (let wait = 0; !window.storageCheck; wait += 100) {
        check(wait < 10000, "the page did not start its checks");
        await sleep(100);
    }
    const ok = await storageCheck.done;
    const summary = document.getElementById("summary").textContent;
    const states = Object.fromEntries(
        [...document.querySelectorAll("#checks li")].map((li) => [li.dataset.check, li.dataset.state])
    );
    check(ok, `summary: ${summary}, states: ${JSON.stringify(states)}`);
    for (const name of ["browser", "secure", "opfs", "allowed", "worker", "sqlite"]) {
        check(states[name] === "ok", `${name}: ${states[name]}`);
    }
    for (const name of ["space", "persistent", "service_worker"]) {
        check(["ok", "info"].includes(states[name]), `${name}: ${states[name]}`);
    }
    const sqlite = document.querySelector('[data-check="sqlite"] .detail').textContent;
    check(/^SQLite 3[.]\\d+[.]\\d+: 1000 rows/.test(sqlite), `sqlite: ${sqlite}`);

    // The test pool is deleted once checked
    const root = await navigator.storage.getDirectory();
    let left = true;
    for (let wait = 0; left && wait < 3000; wait += 100) {
        left = await root.getDirectoryHandle(".pos-storage-check").then(() => true, () => false);
        await sleep(100);
    }
    check(!left, "the test pool was not deleted");

    // A register open in a tab: listed as in use, and its reset is refused
    const worker = new Worker("/pos/storage/worker/db_worker.js?db=pos_check_page&config=7", { type: "module" });
    await new Promise((resolve) => (worker.onmessage = resolve));
    const find = async () =>
        (await storageCheck.listRegisters()).find((r) => r.db === "pos_check_page" && r.config === "7");
    const listed = await find();
    check(listed && listed.inUse, `listed: ${JSON.stringify(listed)}`);
    const refused = await storageCheck.resetRegister("pos_check_page", "7");
    check(!refused.ok && refused.code === "in_use", `reset while open: ${JSON.stringify(refused)}`);

    // Once the register is closed, its reset deletes it
    worker.terminate();
    let reset;
    for (let wait = 0; wait < 3000; wait += 100) {
        reset = await storageCheck.resetRegister("pos_check_page", "7");
        if (reset.ok) {
            break;
        }
        await sleep(100);
    }
    check(reset.ok, `reset once closed: ${JSON.stringify(reset)}`);
    check(!(await find()), "still listed after its reset");
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageCheck(HttpCase):

    def test_worker_check_mode(self):
        self.browser_js('/web/login', CHECK_WORKER_JS)

    def test_check_page(self):
        """ The page, as on the device of a customer: no session """
        self.browser_js('/pos/storage/check', CHECK_PAGE_JS)


SYNC_MODELS_JS = """
// sync_models in the real worker: tables built from fields, columns added, names checked
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
let nextId = 1;
const request = (worker, op, data = {}) =>
    new Promise((resolve) => {
        const id = nextId++;
        worker.addEventListener("message", (event) => {
            if (event.data.type === "res" && event.data.id === id) {
                resolve(event.data);
            }
        });
        worker.postMessage({ type: "req", id, op, data });
    });
const order = (fields) => ({ name: "pos.order", key: "uuid", fields });

(async () => {
    const worker = new Worker("/pos/storage/worker/db_worker.js?db=pos_sync_models&config=1", { type: "module" });
    const ready = await new Promise((resolve) => (worker.onmessage = (event) => resolve(event.data)));
    check(ready.op === "ready", `ready: ${JSON.stringify(ready)}`);

    let reply = await request(worker, "sync_models", { models: [
        order({ uuid: { type: "char" }, amount_total: { type: "monetary" }, __ui_state: { type: "text" } }),
        { name: "product.attribute.custom.value", key: "uuid", fields: { uuid: { type: "char" } } },
    ] });
    check(reply.ok && reply.data.map((r) => r.created).join() === "true,true", `create: ${JSON.stringify(reply)}`);
    let tables = (await request(worker, "status")).data.tables;
    check(tables.pos_order.join() === "uuid,amount_total,__ui_state", `pos_order: ${tables.pos_order}`);
    check(tables.product_attribute_custom_value.join() === "uuid", `custom value: ${tables.product_attribute_custom_value}`);

    // A field added by a module: its column is added
    reply = await request(worker, "sync_models", { models: [order({ uuid: { type: "char" }, table_id: { type: "many2one" } })] });
    check(reply.ok && reply.data[0].added.join() === "table_id", `add: ${JSON.stringify(reply)}`);

    // All or nothing: an invalid name, and the valid model before it is not created either
    reply = await request(worker, "sync_models", { models: [
        { name: "pos.payment", key: "uuid", fields: { uuid: { type: "char" } } },
        order({ 'x" TEXT); DROP TABLE meta; --': { type: "char" } }),
    ] });
    check(!reply.ok && reply.error.code === "bad_request", `invalid: ${JSON.stringify(reply)}`);
    tables = (await request(worker, "status")).data.tables;
    check(!tables.pos_payment && tables.meta, `after the invalid request: ${Object.keys(tables)}`);
    reply = await request(worker, "sync_models", {});
    check(!reply.ok && reply.error.code === "bad_request", `no models: ${JSON.stringify(reply)}`);

    worker.terminate();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""
