# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
from odoo.fields import Command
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
            ('web/normalize.js', 'text/javascript'),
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
            '/pos/storage/web/normalize.js',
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
            'web/collation.js',  # in the folder of normalize.js, but not in its list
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
    // The tables, but those of SQLite for the full-text search (product_search_data...)
    const tables = () =>
        db.selectValues(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT GLOB '*_search_*' ORDER BY name"
        );
    const allTables = () => db.selectValues("SELECT name FROM sqlite_schema WHERE type = 'table'");
    const columns = (table) => db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);

    // A new database gets the current shape
    let result = prepareSchema(db);
    check(result.reset && result.previousVersion === 0, `new: ${JSON.stringify(result)}`);
    check(db.selectValue("PRAGMA user_version") === SCHEMA_VERSION, "version not written");
    check(tables().join() === "meta,outbox,partner_search,pos_category_products,pos_product_order,product_search,withdrawn_records", `tables: ${tables()}`);
    check(columns("outbox").join() === "uuid,position,date,try,type,model,method,ids,values,args,kwargs,fields,options,queue",
        `outbox: ${columns("outbox")}`);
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

    // Another version (older or newer): the copy of the server is dropped and created again,
    // what waits to be sent is kept (tables keyed by uuid: the orders, the outbox)
    db.exec("INSERT INTO pos_order VALUES ('order-1')");
    db.exec("INSERT INTO outbox (uuid, position, type, model) VALUES ('call-1', 1, 'create', 'res.partner')");
    result = prepareSchema(db, { version: SCHEMA_VERSION + 1, tables: ["CREATE TABLE meta2 (key TEXT)"] });
    check(result.reset && result.previousVersion === SCHEMA_VERSION, `bump: ${JSON.stringify(result)}`);
    check(result.kept.sort().join() === "outbox,pos_order", `kept: ${result.kept}`);
    check(tables().join() === "meta2,outbox,pos_order", `tables after bump: ${tables()}`);
    // The full-text tables are dropped with their own tables
    check(!allTables().some((name) => name.includes("_search")), `left: ${allTables()}`);
    check(db.selectValue("SELECT uuid FROM pos_order") === "order-1", "order lost by a reset");
    check(db.selectValue("SELECT model FROM outbox") === "res.partner", "outbox lost by a reset");
    result = prepareSchema(db);
    check(result.reset && tables().join() === "meta,outbox,partner_search,pos_category_products,pos_order,pos_product_order,product_search,withdrawn_records", `back: ${tables()}`);
    check(db.selectValue("SELECT count(*) FROM outbox") === 1, "outbox lost when back");

    // A failed reset leaves the database as it was, version included
    let failed = false;
    try {
        prepareSchema(db, { version: 99, tables: ["CREATE TABLE ok (a)", "CREATE TABLE broken ("] });
    } catch {
        failed = true;
    }
    check(failed, "a broken table did not fail");
    check(db.selectValue("PRAGMA user_version") === SCHEMA_VERSION, "version changed by a failure");
    check(tables().join() === "meta,outbox,partner_search,pos_category_products,pos_order,pos_product_order,product_search,withdrawn_records", `tables after a failure: ${tables()}`);

    // "Reload Data": everything goes, at the same version, what waits to be sent included
    result = prepareSchema(db, { clear: true });
    check(result.reset && !result.kept.length && !tables().includes("pos_order"), `clear: ${tables()}`);
    check(db.selectValue("SELECT count(*) FROM outbox") === 0, "outbox left by a clear");

    db.close();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


DOWNLOAD_TEST_JS = """
// worker/download.js on a real SQLite, in memory, with a server of the test
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
const same = (a, b, message) =>
    check(JSON.stringify(a) === JSON.stringify(b), `${message}: ${JSON.stringify(a)}`);

(async () => {
    const { default: sqlite3InitModule } = await import("/pos/storage/lib/index.mjs");
    const { prepareSchema, syncModelTable } = await import("/pos/storage/worker/schema.js");
    const { prepareSearchIndexes, searchProducts, writeIndexedRecords } = await import(
        "/pos/storage/worker/search.js"
    );
    const { CatalogDownload, PACKET, purgeWithdrawn } = await import(
        "/pos/storage/worker/download.js"
    );
    const { listProducts } = await import("/pos/storage/worker/catalog.js");
    const sqlite3 = await sqlite3InitModule();
    const db = new sqlite3.oo1.DB(":memory:");
    prepareSchema(db);
    const types = (fields) =>
        Object.fromEntries(Object.entries(fields).map(([name, type]) => [name, { type }]));
    const tables = {
        "product.template": {
            name: "char", barcode: "char", available_in_pos: "boolean", active: "boolean",
            pos_categ_ids: "many2many", product_variant_ids: "one2many", taxes_id: "many2many",
            is_favorite: "boolean", pos_sequence: "integer", extra: "json",
        },
        "product.product": {
            display_name: "char", barcode: "char", product_tmpl_id: "many2one",
            product_template_attribute_value_ids: "many2many",
        },
        "product.pricelist": { name: "char", item_ids: "one2many" },
        "product.pricelist.item": {
            product_tmpl_id: "many2one", pricelist_id: "many2one", fixed_price: "float",
        },
        "account.tax": { name: "char" },
    };
    for (const [name, fields] of Object.entries(tables)) {
        syncModelTable(db, { name, key: "id", fields: types({ write_date: "datetime", ...fields }) });
    }
    syncModelTable(db, { name: "pos.order.line", key: "uuid", fields: types({
        product_id: "many2one", tax_ids: "many2many", attribute_value_ids: "many2many",
    }) });
    prepareSearchIndexes(db);

    // The server: its records, the calls it got, and what happens before it answers one
    const OLD = "2026-01-01 10:00:00";
    const NEW = "2026-01-02 10:00:00";
    const seconds = (date) => Date.parse(date.replace(" ", "T") + "Z") / 1000;
    const server = Object.fromEntries(Object.keys(tables).map((model) => [model, new Map()]));
    const put = (model, record) => server[model].set(record.id, { write_date: OLD, ...record });
    const product = (id, name, more = {}) => {
        put("product.template", {
            id, name, active: true, available_in_pos: true, pos_categ_ids: [1],
            product_variant_ids: [id + 1000], taxes_id: [1], barcode: `T${id}`, ...more,
        });
        put("product.product", {
            id: id + 1000, display_name: name, product_tmpl_id: id, barcode: `T${id}`,
        });
    };
    let calls = [];
    let before = () => {};
    const callServer = async (model, method, args) => {
        calls.push([method, args[1]]);
        // Products asked by their ids: also those out of the categories of the register
        const isListed = (name, { id, unlisted }) =>
            args[1] ? name !== "product.template" || args[1].includes(id) : !unlisted;
        const answer = method === "load_catalog_inventory"
            ? Object.fromEntries(Object.entries(server).map(([name, records]) => {
                const list = [...records.values()].filter((r) => isListed(name, r));
                return [name, [list.map((r) => r.id), list.map((r) => seconds(r.write_date))]];
            }))
            : Object.fromEntries(Object.entries(args[1]).map(([name, ids]) => [
                name, ids.map((id) => server[name].get(id)).filter(Boolean),
            ]));
        await before(method, args[1]);
        return answer;
    };
    let changes = [];
    const download = new CatalogDownload({ db, callServer, onChange: (change) => changes.push(change) });
    const run = async () => {
        calls = [];
        changes = [];
        return download.run({ sessionId: 1, jsonFields: { "product.template": ["extra"] } });
    };
    const names = () => db.selectValues("SELECT name FROM product_template ORDER BY id");
    const listed = () => listProducts(db, { groups: [[1]], limit: 100 }).groups[0].ids;

    // First time: everything, the product after what points to it
    put("account.tax", { id: 1, name: "Tax" });
    put("product.pricelist", { id: 1, name: "List", item_ids: [1] });
    put("product.pricelist.item", { id: 1, product_tmpl_id: 1, pricelist_id: 1, fixed_price: 5 });
    product(1, "Alpha", { extra: "text" });
    product(2, "Beta");
    let result = await run();
    same(result, { written: 7, withdrawn: 0, deleted: 0 }, "first download");
    same(changes, [], "the page has none of them");
    same(calls.map(([method, packet]) => packet ? Object.keys(packet) : method), [
        "load_catalog_inventory",
        ["account.tax", "product.pricelist.item", "product.product"],
        ["product.pricelist", "product.template"],
    ], "order of the packets");
    same(searchProducts(db, { query: "alp" }), [1], "indexed");
    check(db.selectValue("SELECT extra FROM product_template WHERE id = 1") === '"text"', "json text");

    // Nothing changed: the inventory only
    result = await run();
    same([result.written, calls.length, changes.length], [0, 1, 0], "nothing changed");

    // A product changed, a variant changed: its product is asked again
    product(1, "Alpha 2", { write_date: NEW });
    server["product.product"].get(1002).write_date = NEW;
    await run();
    same(calls.slice(1).map(([, packet]) => packet), [
        { "product.product": [1002] }, { "product.template": [1, 2] },
    ], "changed");
    same(names(), ["Alpha 2", "Beta"], "names");

    // Products and rule not listed any more, one of them in an order kept
    product(3, "Gamma");
    await run();
    writeIndexedRecords(db, { writes: { "pos.order.line": [{ uuid: "l", product_id: 1001, tax_ids: [1] }] } });
    for (const id of [1, 3]) {
        server["product.template"].delete(id);
        server["product.product"].delete(id + 1000);
    }
    server["product.pricelist.item"].delete(1);
    server["product.pricelist"].get(1).item_ids = [];
    result = await run();
    same(result, { written: 1, withdrawn: 4, deleted: 1 }, "withdrawn");
    check(db.selectValue("SELECT item_ids FROM product_pricelist") === "[]", "rules of the pricelist");
    same(changes, [{
        changed: {},
        withdrawn: { "product.product": [1001, 1003], "product.template": [1, 3] },
        deleted: { "product.pricelist.item": [1] },
    }, {
        changed: { "product.pricelist": [1] }, withdrawn: {}, deleted: {},
    }], "changes");
    same(names(), ["Alpha 2", "Beta", "Gamma"], "still readable");
    same(listed(), [2], "not listed any more");
    same(searchProducts(db, { query: "alp" }), [], "not found any more");
    check(!db.selectValue("SELECT count(*) FROM product_product WHERE barcode IN ('T1', 'T3')"), "still scanned");
    same(await run(), { written: 0, withdrawn: 0, deleted: 0 }, "withdrawn once");

    // Next start: the one of the order stays until the order is gone
    purgeWithdrawn(db);
    same(names(), ["Alpha 2", "Beta"], "purged");
    same(db.selectValues("SELECT id FROM product_product ORDER BY id"), [1001, 1002], "variants purged");
    // Back in the PoS, with the same date: whole again
    product(1, "Alpha 2", { write_date: NEW });
    result = await run();
    same([listed(), searchProducts(db, { query: "alp" })], [[1, 2], [1]], "back");
    purgeWithdrawn(db);
    same(names(), ["Alpha 2", "Beta"], "not purged once back");
    server["product.template"].delete(1);
    server["product.product"].delete(1001);
    await run();
    writeIndexedRecords(db, { deletes: { "pos.order.line": ["l"] } });
    purgeWithdrawn(db);
    same(names(), ["Beta"], "purged once the order is gone");
    check(!db.selectValue("SELECT count(*) FROM withdrawn_records"), "marks left");

    // A product of a category the register does not show, received when it was scanned: it stays,
    // and follows its changes
    product(4, "Scanned", { unlisted: true });
    writeIndexedRecords(db, { writes: { "product.template": [{ ...server["product.template"].get(4), name: "Scanned old", write_date: "2025-01-01 10:00:00" }] } });
    result = await run();
    same([result.withdrawn, names()], [0, ["Beta", "Scanned"]], "scanned");
    same(calls.filter(([method]) => method === "load_catalog_inventory").map(([, ids]) => ids), [undefined, [4]], "asked again");
    server["product.template"].delete(4);
    server["product.product"].delete(1004);
    result = await run();
    same(result.withdrawn, 2, "scanned, then gone");
    purgeWithdrawn(db);
    same(names(), ["Beta"], "scanned, then purged");

    // What the page receives meanwhile: a product created stays, a more recent one is kept
    put("product.template", { ...server["product.template"].get(2), name: "Beta old", write_date: NEW });
    before = (method, packet) => {
        if (method === "load_catalog_inventory") {
            writeIndexedRecords(db, { writes: { "product.template": [
                { id: 9, name: "Created", write_date: NEW },
            ] } });
        } else if (method === "load_catalog_records" && packet["product.template"]) {
            writeIndexedRecords(db, { writes: { "product.template": [
                { id: 2, name: "Beta recent", write_date: "2026-01-03 10:00:00" },
            ] } });
        }
    };
    result = await run();
    same(names(), ["Beta recent", "Created"], "received meanwhile");
    same([result.written, result.withdrawn], [0, 0], "nothing written over");
    before = () => {};

    // A cut: what is written stays, the next run asks for the rest only
    for (let id = 10; id < 10 + PACKET + 50; id++) {
        product(id, `Many ${id}`);
    }
    product(9, "Created", { write_date: NEW });
    before = () => {
        if (calls.length === 5) {
            throw Object.assign(new Error("cut"), { code: "offline" });
        }
    };
    let error;
    await run().catch((e) => (error = e));
    check(error?.code === "offline", `cut: ${error}`);
    before = () => {};
    const [first, second] = [run(), download.run({ sessionId: 1 })];
    check((await first) === (await second), "two runs at the same time");
    const asked = calls.slice(1).map(([, packet]) => Object.keys(packet).join());
    check(asked.length === 1 && asked[0] === "product.template" && names().length === PACKET + 52,
        `resumed: ${asked} ${names().length}`);

    // The server lists nothing: not believed
    server["product.template"].clear();
    error = null;
    await run().catch((e) => (error = e));
    check(error?.code === "server_error" && names().length === PACKET + 52, "emptied");
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


@odoo.tests.tagged('post_install', '-at_install')
class TestPosStorageSchema(HttpCase):

    def test_schema(self):
        """ worker/schema.js with a real SQLite: versions, and tables that follow the fields """
        self.browser_js('/web/login', SCHEMA_TEST_JS)

    def test_records(self):
        """ worker/records.js with a real SQLite: what changed, in one transaction """
        self.browser_js('/web/login', RECORDS_TEST_JS)

    def test_search_index(self):
        """ worker/search.js with a real SQLite: the worker indexes the text of the products and
        customers, as the PoS computes it, at each write; they are found and sorted as the PoS
        does in memory """
        self.browser_js('/web/login', SEARCH_TEST_JS)

    def test_download(self):
        """ worker/download.js with a real SQLite: downloads what is missing or changed, withdraws
        what left the catalog, resumes after a cut """
        self.browser_js('/web/login', DOWNLOAD_TEST_JS)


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


DOWNLOAD_IN_POS_JS = """
// The real worker asks the real server, from an open register that loaded a part of the catalog
(async () => {
    for (let wait = 0; !window.posmodel?.data.serverCache?.booted; wait += 100) {
        if (wait > 30000) {
            throw new Error("the PoS did not load");
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    const { data } = posmodel;
    // The check the PoS starts by itself comes later: this one only
    data.refreshCatalog = async () => null;
    const storage = await data.storage;
    const inMemory = data.models["product.template"].length;
    const params = { sessionId: odoo.pos_session_id };
    const inventory = await data.orm.call("pos.session", "load_catalog_inventory", [[odoo.pos_session_id]]);
    await data.serverCache._queue((client) => data.serverCache._prepareTables(client, Object.keys(inventory)));
    if (inMemory >= inventory["product.template"][0].length) {
        throw new Error(`the whole catalog is in memory: ${inMemory}`);
    }

    const result = await storage.request("download_catalog", params);
    const kept = await storage.request("read_ids", { models: Object.keys(inventory) });
    for (const [model, [listed]] of Object.entries(inventory)) {
        const sorted = (ids) => JSON.stringify([...ids].sort((a, b) => a - b));
        const keptIds = kept[model].map(([id]) => id);
        if (sorted(keptIds) !== sorted(listed)) {
            throw new Error(`${model}: ${sorted(keptIds)} kept, ${sorted(listed)} listed`);
        }
    }
    for (const [model, [listed, listedDates]] of Object.entries(inventory)) {
        const dates = new Map(kept[model]);
        const wrong = listed.map((id, i) => [id, listedDates[i]]).find(([id, date]) => Date.parse(`${dates.get(id)?.replace(" ", "T")}Z`) / 1000 !== date);
        if (wrong) {
            throw new Error(`${model}: listed ${wrong}, kept ${dates.get(wrong[0])}`);
        }
    }
    const again = await storage.request("download_catalog", params);
    if (!result.written || again.written || again.withdrawn || again.deleted) {
        throw new Error(`first: ${JSON.stringify(result)}, again: ${JSON.stringify(again)}`);
    }
    if (data.models["product.template"].length !== inMemory) {
        throw new Error("the memory changed");
    }
    // The same values as those the page receives and writes itself
    const template = data.models["product.template"].getAll().find(({ active }) => active);
    const requests = [{ model: "product.template", field: "id", values: [template.id] }];
    const [[before]] = await storage.request("find_records", { requests });
    await storage.request("write_records", {
        writes: { "product.template": [{ id: template.id, write_date: null }] },
    });
    await storage.request("download_catalog", params);
    const [[after]] = await storage.request("find_records", { requests });
    if (JSON.stringify(before) !== JSON.stringify(after)) {
        throw new Error(`page: ${JSON.stringify(before)}, worker: ${JSON.stringify(after)}`);
    }
    const error = await storage.request("download_catalog", { sessionId: 999999999 }).catch((e) => e);
    if (error.code !== "server_error") {
        throw new Error(`unknown session: ${error.code} ${error.message}`);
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

    def test_new_engine_downloads_the_catalog(self):
        """ The worker downloads the products the PoS did not load, straight from the server """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.hot_product_count', 3)
        self.env['product.template'].create([
            {'name': f'Storage Downloaded {number}', 'available_in_pos': True} for number in range(8)
        ])
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.browser_js(f'/pos/ui/{self.main_pos_config.id}', DOWNLOAD_IN_POS_JS, login='pos_user')

    def test_legacy_engine_starts_no_storage(self):
        self._open_pos('legacy')

    def test_new_engine_order_survives_reload(self):
        """ An order in progress, with its selected line, comes back after a reload """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextOrderSurvivesReloadTour', login='pos_user')

    def test_new_engine_reload_data(self):
        """ "Reload Data" empties the local database: the order in progress does not come back """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextReloadDataTour', login='pos_user')

    def test_new_engine_server_cache(self):
        """ The server data is kept: the PoS starts again from it, online and offline """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextServerCacheTour', login='pos_user')

    def test_new_engine_missing_records(self):
        """ A product missing in memory is read from the local database, at the same price; so are
        the product, the packaging and the customer of a scanned barcode """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        product = self.env['product.template'].create({
            'name': 'Storage Priced Product',
            'available_in_pos': True,
            'list_price': 100,
            'taxes_id': False,
            'barcode': 'STORAGE-PRODUCT',
        })
        packed_product = self.env['product.template'].create({
            'name': 'Storage Packed Product',
            'available_in_pos': True,
            'taxes_id': False,
        })
        self.env['product.uom'].create({
            'barcode': 'STORAGE-PACK',
            'product_id': packed_product.product_variant_id.id,
            'uom_id': self.env.ref('uom.product_uom_pack_6').id,
        })
        self.env['res.partner'].create({'name': 'Storage Scanned Partner', 'barcode': '042STORAGE'})
        pricelist = self.env['product.pricelist'].create({
            'name': 'Storage Pricelist',
            'item_ids': [
                # Of two rules of the same quantity, the first one sent applies: the last created
                Command.create({
                    'applied_on': '1_product', 'product_tmpl_id': product.id,
                    'compute_price': 'fixed', 'fixed_price': price,
                }) for price in (41, 42)
            ] + [Command.create({
                'applied_on': '0_product_variant', 'product_tmpl_id': product.id,
                'product_id': product.product_variant_id.id, 'min_quantity': 5,
                'compute_price': 'fixed', 'fixed_price': 7,
            })],
        })
        self.main_pos_config.write({
            'use_pricelist': True,
            'available_pricelist_ids': [Command.link(pricelist.id)],
        })
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextMissingRecordsTour', login='pos_user')

    def test_new_engine_reopened_order(self):
        """ The product of an order reloaded or reopened comes from the local database """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.env['product.template'].create({
            'name': 'Storage Reopened Product',
            'available_in_pos': True,
            'is_favorite': True,
        })
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextReopenedOrderTour', login='pos_user')

    def test_new_engine_partner_list(self):
        """ The customer list without a word comes from the local database, page by page """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_customer_count', 5000)
        self.env['res.partner'].create([{'name': f'000 Client {number:03}'} for number in range(1, 131)])
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextPartnerListTour', login='pos_user')

    def test_new_engine_category(self):
        """ The products of a category are listed from the local database, page by page """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        big, other = self.env['pos.category'].create([{'name': 'Storage Big'}, {'name': 'Storage Other'}])
        self.env['product.template'].create([{
            'name': f'Storage Big {number:03}',
            'available_in_pos': True,
            'pos_categ_ids': [Command.link(big.id)],
            'pos_sequence': number,
        } for number in range(1, 131)] + [{
            'name': 'Storage Other Product',
            'available_in_pos': True,
            'pos_categ_ids': [Command.link(other.id)],
        }])
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextCategoryTour', login='pos_user')

    def test_new_engine_hot_set(self):
        """ The PoS starts with a part of the catalog in memory: the first products and every
        combo. The rest is downloaded in the background, and found when needed, also offline """
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_str('point_of_sale.storage_engine', 'new')
        # As many as the first page of the product screen, which loads what it shows
        ICP.set_int('point_of_sale.hot_product_count', 100)
        category = self.env['pos.category'].create({'name': 'Hot Category'})
        self.env['product.template'].create([{
            'name': f'Hot First {number:02}', 'available_in_pos': True, 'is_favorite': True, 'taxes_id': False,
        } for number in range(100)])
        cold = self.env['product.template'].create([{
            'name': f'Hot Cold {number:02}', 'available_in_pos': True, 'pos_sequence': 1000 + number,
            'list_price': 100, 'taxes_id': False, 'barcode': f'HOT-COLD-{number}', 'pos_categ_ids': category.ids,
        } for number in range(20)])
        self.env['product.template'].create({
            'name': 'Hot Combo', 'type': 'combo', 'available_in_pos': True, 'pos_sequence': 2000,
            'combo_ids': [Command.create({
                'name': 'Hot Choice',
                'combo_item_ids': [Command.create({'product_id': cold[19].product_variant_id.id})],
            })],
        })
        pricelist = self.env['product.pricelist'].create({
            'name': 'Hot List',
            'item_ids': [
                Command.create({'applied_on': '3_global', 'compute_price': 'fixed', 'fixed_price': 9}),
                Command.create({
                    'applied_on': '1_product', 'product_tmpl_id': cold[1].id,
                    'compute_price': 'fixed', 'fixed_price': 42,
                }),
            ],
        })
        self.main_pos_config.write({
            'use_pricelist': True,
            'available_pricelist_ids': [Command.set(pricelist.ids)],
            'pricelist_id': pricelist.id,
        })
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextHotSetTour', login='pos_user')

    def test_new_engine_catalog_refresh(self):
        """ The worker checks the catalog: the products and prices in memory follow, not the order
        in progress; a product created since is found without the server """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        names = ['Catalog Priced', 'Catalog Other', 'Catalog Unruled', 'Catalog Ruled Later', 'Catalog Gone']
        products = self.env['product.template'].create([{
            'name': name, 'available_in_pos': True, 'list_price': 100, 'taxes_id': False, 'is_favorite': True,
        } for name in names])
        priced, other, unruled, ruled_later, gone = products
        gone.barcode = 'CATALOG-GONE'

        def rule(product, price):
            return {
                'applied_on': '1_product', 'product_tmpl_id': product.id,
                'compute_price': 'fixed', 'fixed_price': price,
            }

        pricelist = self.env['product.pricelist'].create({
            'name': 'Catalog List',
            'item_ids': [Command.create(rule(priced, 10)), Command.create(rule(other, 20)), Command.create(rule(unruled, 30))],
        })
        self.main_pos_config.write({
            'use_pricelist': True,
            'available_pricelist_ids': [Command.set(pricelist.ids)],
            'pricelist_id': pricelist.id,
        })
        # The write_date of the server changes to the second
        self.env.cr.execute("UPDATE product_template SET write_date = write_date - interval '1 hour'")
        self.env.cr.execute("UPDATE product_product SET write_date = write_date - interval '1 hour'")
        self.env.cr.execute("UPDATE product_pricelist_item SET write_date = write_date - interval '1 hour'")
        self.env.invalidate_all()

        def storage_test_change_catalog(configs):
            env = configs.sudo().env
            pricelist.with_env(env).item_ids.filtered(lambda r: r.product_tmpl_id == priced).fixed_price = 15
            pricelist.with_env(env).item_ids.filtered(lambda r: r.product_tmpl_id == unruled).unlink()
            pricelist.with_env(env).item_ids = [Command.create(rule(ruled_later, 7))]
            gone.with_env(env).available_in_pos = False
            env['product.template'].create({
                'name': 'Catalog Created', 'available_in_pos': True, 'list_price': 33, 'taxes_id': False,
            })
            return True

        # Called by the tour, as the changes come once the PoS is open
        config_class = self.env.registry['pos.config']
        config_class.storage_test_change_catalog = storage_test_change_catalog
        self.addCleanup(delattr, config_class, 'storage_test_change_catalog')
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextCatalogRefreshTour', login='pos_user')

    def test_new_engine_product_search(self):
        """ The products are searched by the worker, and found as in memory """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextProductSearchTour', login='pos_user')

    def test_new_engine_partner_search(self):
        """ The customers are searched by the worker, by name or phone, and set on the order """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.env['res.partner'].create([
            {'name': 'Storage Search Alpha', 'phone': '+32 478 11 22 33'},
            {'name': 'Storage Search Beta', 'phone': '+32 499 00 00 00'},
        ])
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextPartnerSearchTour', login='pos_user')

    def test_new_engine_outbox(self):
        """ Calls queued offline survive a reload, and are replayed once back online: one the
        server refuses does not hold the next one back """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        partner = self.env['res.partner'].create({'name': 'Storage Outbox Partner'})
        self.start_tour(f'/pos/ui/{self.main_pos_config.id}', 'StorageNextOutboxTour', login='pos_user')
        self.assertEqual(partner.name, 'Renamed offline')

    def test_new_engine_writes_the_orders(self):
        """ The changes of an order reach the local database, only what changed """
        self.env['ir.config_parameter'].sudo().set_str('point_of_sale.storage_engine', 'new')
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.browser_js(f'/pos/ui/{self.main_pos_config.id}', ORDERS_IN_POS_JS, login='pos_user')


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

    // A register with an order and a call queued offline, closed: its reset is refused, its
    // data would be lost
    const open = async (config) => {
        const register = new Worker(`/pos/storage/worker/db_worker.js?db=pos_check_page&config=${config}`, { type: "module" });
        await new Promise((resolve) => (register.onmessage = resolve));
        let id = 0;
        register.ask = (op, data = {}) =>
            new Promise((resolve, reject) => {
                const reqId = ++id;
                register.addEventListener("message", ({ data: message }) => {
                    if (message.type === "res" && message.id === reqId) {
                        (message.ok ? resolve : reject)(message.data ?? message.error);
                    }
                });
                register.postMessage({ type: "req", id: reqId, op, data });
            });
        return register;
    };
    let register = await open(8);
    await register.ask("sync_models", { models: [{ name: "pos.order", key: "uuid", fields: { uuid: { type: "char" }, lines: { type: "one2many" } } }] });
    await register.ask("write_records", { writes: {
        "pos.order": [{ uuid: "o1", lines: ["l1"] }, { uuid: "o2", lines: [] }],
        outbox: [{ uuid: "c1", position: 1, type: "write", model: "res.partner" }],
    } });
    register.terminate();
    let pending;
    for (let wait = 0; wait < 3000; wait += 100) {
        pending = await storageCheck.resetRegister("pos_check_page", "8");
        if (pending.code !== "in_use") {
            break;
        }
        await sleep(100);
    }
    // The empty order (no line) does not count
    check(!pending.ok && pending.code === "pending" && pending.orders === 1 && pending.outbox === 1,
        `reset with pending data: ${JSON.stringify(pending)}`);
    check(await (async () => (await storageCheck.listRegisters()).some((r) => r.config === "8"))(),
        "deleted with pending data");
    // Once sent (nothing left), the reset goes through
    register = await open(8);
    await register.ask("write_records", { deletes: { "pos.order": ["o1"], outbox: ["c1"] } });
    register.terminate();
    for (let wait = 0; wait < 3000; wait += 100) {
        reset = await storageCheck.resetRegister("pos_check_page", "8");
        if (reset.ok) {
            break;
        }
        await sleep(100);
    }
    check(reset.ok, `reset once sent: ${JSON.stringify(reset)}`);

    // What it holds cannot be checked (here the worker refuses to start: bad_request): not
    // reset, it may hold data to send
    const pools = await root.getDirectoryHandle(".pos-storage", { create: true });
    const dbFolder = await pools.getDirectoryHandle("pos_check_page", { create: true });
    await dbFolder.getDirectoryHandle("abc", { create: true });
    const unchecked = await storageCheck.resetRegister("pos_check_page", "abc");
    check(!unchecked.ok && unchecked.code === "unchecked", `reset unchecked: ${JSON.stringify(unchecked)}`);
    check(await dbFolder.getDirectoryHandle("abc").then(() => true, () => false), "deleted unchecked");
    await pools.removeEntry("pos_check_page", { recursive: true });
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


RECORDS_TEST_JS = """
// worker/records.js on a real SQLite, in memory: UPSERT, conversions, deletes, all or nothing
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
    const { syncModelTable } = await import("/pos/storage/worker/schema.js");
    const { writeRecords } = await import("/pos/storage/worker/records.js");
    const sqlite3 = await sqlite3InitModule();
    const db = new sqlite3.oo1.DB(":memory:");
    syncModelTable(db, { name: "pos.order", key: "uuid", fields: {
        uuid: { type: "char" }, amount_total: { type: "monetary" }, is_tipped: { type: "boolean" },
        lines: { type: "one2many" }, note: { type: "char" }, __ui_state: { type: "text" },
    } });
    const row = (uuid) => db.selectObject("SELECT * FROM pos_order WHERE uuid = ?", [uuid]);

    let result = writeRecords(db, { writes: { "pos.order": [
        { uuid: "a", amount_total: 5.5, is_tipped: true, lines: [1, 2], note: undefined, __ui_state: '{"s":1}', unknown: "x" },
        { uuid: "b", amount_total: 1, is_tipped: false, lines: [] },
    ] } });
    check(result.written === 2, `written: ${JSON.stringify(result)}`);
    const a = row("a");
    check(a.amount_total === 5.5 && a.is_tipped === 1 && a.lines === "[1,2]" && a.note === null && a.__ui_state === '{"s":1}',
        `a: ${JSON.stringify(a)}`);
    // False is NULL: also the value of an empty field in Odoo, which must not come back as 0
    check(row("b").is_tipped === null && row("b").lines === "[]", `b: ${JSON.stringify(row("b"))}`);

    // The same uuid again: updated, not duplicated
    writeRecords(db, { writes: { "pos.order": [{ uuid: "a", amount_total: 7, lines: [1] }] } });
    check(row("a").amount_total === 7 && row("a").lines === "[1]" && row("a").__ui_state === '{"s":1}',
        `updated: ${JSON.stringify(row("a"))}`);
    check(db.selectValue("SELECT count(*) FROM pos_order") === 2, "duplicated");

    // Read back as the tables keep them; a model without table yet has none
    const { readRecords } = await import("/pos/storage/worker/records.js");
    const read = readRecords(db, ["pos.order", "pos.payment"]);
    check(read["pos.order"].length === 2 && read["pos.payment"].length === 0, `read: ${JSON.stringify(read)}`);
    check(read["pos.order"].find((r) => r.uuid === "a").lines === "[1]", "read values");

    result = writeRecords(db, { deletes: { "pos.order": ["b", "unknown"] } });
    check(result.deleted === 1 && !row("b"), `deleted: ${JSON.stringify(result)}`);

    // All or nothing: a record without its key, and the valid write before it is undone
    expectError(() => writeRecords(db, { writes: { "pos.order": [{ uuid: "c" }, { amount_total: 1 }] } }), "bad_request");
    check(!row("c"), "a failed write left a record");
    expectError(() => writeRecords(db, { writes: { "pos.payment": [{ uuid: "p" }] } }), "bad_request");

    // The values the server adds out of the fields: kept together; a part of a record leaves them
    syncModelTable(db, { name: "product.tag", key: "id", fields: { name: { type: "char" }, __extra: { type: "text" } } });
    writeRecords(db, { writes: { "product.tag": [{ id: 1, name: "A", _special: true, _list: [[1, 2]] }] } });
    writeRecords(db, { writes: { "product.tag": [{ id: 1, name: "B" }] } });
    const tag = db.selectObject("SELECT * FROM product_tag");
    check(tag.name === "B" && tag.__extra === '{"_special":true,"_list":[[1,2]]}', `extras: ${JSON.stringify(tag)}`);

    // The server data, keyed by id: an integer, or a text for some records (ir.ui.view)
    syncModelTable(db, { name: "product.product", key: "id", fields: {
        name: { type: "char" }, write_date: { type: "datetime" },
    } });
    syncModelTable(db, { name: "ir.ui.view", key: "id", fields: { arch: { type: "text" } } });
    writeRecords(db, { writes: {
        "product.product": [{ id: 3, name: "Desk", write_date: "2026-12-01 10:00:00" }, { id: 4, name: "Chair" }],
        "ir.ui.view": [{ id: "b8b2d5aa", arch: "<t/>" }],
    } });
    // Which records the tables keep, without reading them: [id, write_date], none when the
    // model has no write_date column, or no table yet
    const { readIds } = await import("/pos/storage/worker/records.js");
    const ids = readIds(db, ["product.product", "ir.ui.view", "pos.category"]);
    check(JSON.stringify(ids) === JSON.stringify({
        "product.product": [[3, "2026-12-01 10:00:00"], [4, null]],
        "ir.ui.view": [["b8b2d5aa", null]],
        "pos.category": [],
    }), `ids: ${JSON.stringify(ids)}`);
    expectError(() => readIds(db, ["bad name;"]), "bad_request");

    // Some records, by id or by the record they point to, in the order they were written
    const { findRecords } = await import("/pos/storage/worker/records.js");
    const itemFields = { name: { type: "char" }, product_tmpl_id: { type: "many2one" }, product_id: { type: "many2one" } };
    syncModelTable(db, { name: "product.pricelist.item", key: "id", fields: itemFields });
    writeRecords(db, { writes: { "product.pricelist.item": [
        { id: 9, name: "ten", product_tmpl_id: 1 }, { id: 2, name: "one", product_tmpl_id: 1 },
        { id: 5, name: "other", product_tmpl_id: 2 }, { id: 6, name: "all", product_tmpl_id: false },
    ] } });
    // Updated: it keeps its place
    writeRecords(db, { writes: { "product.pricelist.item": [{ id: 9, name: "nine" }] } });
    const find = (model, field, values) => findRecords(db, [{ model, field, values }])[0].map((r) => r.name).join();
    check(find("product.product", "id", [4, 3, 99]) === "Desk,Chair", "found by id");
    check(find("product.pricelist.item", "product_tmpl_id", [1]) === "nine,one", "found by product");
    check(find("product.pricelist.item", "unknown", [1]) === "" && find("pos.category", "id", [1]) === "", "found nothing");
    check(find("product.product", "id", Array.from({ length: 40000 }, (_, i) => i)) === "Desk,Chair", "many ids");
    expectError(() => findRecords(db, [{ model: "product.product", field: "id;", values: [] }]), "bad_request");
    // Without reading the whole table: through the index
    const plan = db.selectObjects(`EXPLAIN QUERY PLAN SELECT * FROM product_pricelist_item
        WHERE "product_tmpl_id" IN (SELECT value FROM json_each('[1]')) ORDER BY rowid`);
    check(plan.some(({ detail }) => detail.includes("product_pricelist_item_product_tmpl_id")), `plan: ${JSON.stringify(plan)}`);

    // What waits to be sent: orders with lines, calls queued offline
    const { countPending } = await import("/pos/storage/worker/records.js");
    // Order "a" still has a line, and there is no outbox table yet
    check(JSON.stringify(countPending(db)) === JSON.stringify({ orders: 1, outbox: 0 }),
        `before the outbox: ${JSON.stringify(countPending(db))}`);
    db.exec("CREATE TABLE outbox (uuid TEXT PRIMARY KEY, position INTEGER)");
    // An order without lines does not count
    writeRecords(db, { writes: {
        "pos.order": [{ uuid: "c", lines: [] }],
        outbox: [{ uuid: "x", position: 1 }],
    } });
    check(JSON.stringify(countPending(db)) === JSON.stringify({ orders: 1, outbox: 1 }),
        `pending: ${JSON.stringify(countPending(db))}`);
    db.close();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


SEARCH_TEST_JS = """
// worker/search.js on a real SQLite, in memory: the worker indexes the text of the products
// and customers, as the PoS computes it, from the rows it writes; and both searches
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};

(async () => {
    const { default: sqlite3InitModule } = await import("/pos/storage/lib/index.mjs");
    const { prepareSchema, syncModelTable } = await import("/pos/storage/worker/schema.js");
    const { prepareSearchIndexes, writeIndexedRecords } = await import("/pos/storage/worker/search.js");
    const sqlite3 = await sqlite3InitModule();
    const db = new sqlite3.oo1.DB(":memory:");
    prepareSchema(db);
    const text = (id) => db.selectValue("SELECT text FROM product_search WHERE rowid = ?", [id]);
    const count = () => db.selectValue("SELECT count(*) FROM product_search");
    const write = (writes, deletes = {}) => writeIndexedRecords(db, { writes, deletes });

    // The deletes are followed once the table of the products exists
    check(prepareSearchIndexes(db).length === 0, "followed without the table");
    const model = (name, fields) => syncModelTable(db, { name, key: "id", fields: { id: {}, ...fields } });
    model("product.template", { name: { type: "char" }, default_code: { type: "char" },
        barcode: { type: "char" }, product_variant_ids: { type: "one2many" } });
    model("product.product", { display_name: { type: "char" }, barcode: { type: "char" },
        default_code: { type: "char" }, product_tmpl_id: { type: "many2one" },
        product_template_attribute_value_ids: { type: "many2many" } });
    model("product.template.attribute.value", { name: { type: "char" } });
    check(prepareSearchIndexes(db).join() === "product_template", "not followed");
    check(prepareSearchIndexes(db).join() === "product_template", "not followed again");

    // Written alone, before its variants: its own text
    write({ "product.template": [
        { id: 1, name: "Café", default_code: "CF01", barcode: "4006", product_variant_ids: [10, 11] },
        { id: 2, name: "Thé", product_variant_ids: [] },
        { id: "x-1", name: "Sucre" }, // a text id: not indexed
    ] });
    check(text(1) === "cafe cf01 4006", `alone: ${text(1)}`);
    check(text(2) === "the" && count() === 2, `others: ${text(2)}, ${count()}`);
    check(db.selectValue("SELECT name FROM product_search WHERE rowid = 1") === "cafe", "name");
    // Then its variants and their attribute values: their text after its own
    write({
        "product.product": [
            { id: 10, display_name: "Café (Noir)", barcode: "5001", product_tmpl_id: 1,
                product_template_attribute_value_ids: [100] },
            { id: 11, display_name: "Café (Lait)", product_tmpl_id: 1,
                product_template_attribute_value_ids: [101] },
        ],
        "product.template.attribute.value": [{ id: 100, name: "Noir" }, { id: 101, name: "Lait" }],
    });
    check(text(1) === "cafe cf01 4006 cafe (noir) 5001 noir cafe (lait) lait", `variants: ${text(1)}`);
    // An attribute value renamed: the text of the products of its variants
    write({ "product.template.attribute.value": [{ id: 100, name: "Black" }] });
    check(text(1) === "cafe cf01 4006 cafe (noir) 5001 black cafe (lait) lait", `renamed: ${text(1)}`);
    // A variant deleted: out of the text of its product
    write({}, { "product.product": [11] });
    check(text(1) === "cafe cf01 4006 cafe (noir) 5001 black", `variant deleted: ${text(1)}`);
    // A product deleted: out of the index
    write({}, { "product.template": [1, "x-1"] });
    check(text(1) === undefined && count() === 1, `deleted: ${count()}`);
    // A failed write leaves the index as it was
    let failed = false;
    try {
        write({ "product.template": [{ id: 2, name: "Thé vert" }, { name: "no id" }] });
    } catch {
        failed = true;
    }
    check(failed && text(2) === "the", `failed write: ${text(2)}`);

    // The customers: the text of ResPartner.searchString, their normalized name and barcode
    model("res.partner", { name: { type: "char" }, barcode: { type: "char" }, phone: { type: "char" },
        email: { type: "char" }, vat: { type: "char" }, parent_name: { type: "char" },
        address: { type: "char" } });
    check(prepareSearchIndexes(db).join() === "product_template,res_partner", "customers not followed");
    write({ "res.partner": [
        { id: 7, name: "Élise", barcode: "CUST007", phone: "+32 (478) 12-34-56", email: "elise@x.be",
            parent_name: "Acmé", address: "Rue Haute 3, 1000 Bruxelles" },
        { id: 8, name: "Marc", phone: "+ - ()" }, // a phone of nothing but separators: left out
    ] });
    const partner = (id) => db.selectObject("SELECT text, name, barcode FROM partner_search WHERE rowid = ?", [id]);
    check(JSON.stringify(partner(7)) === JSON.stringify({
        text: "elise cust007 32478123456 elise@x.be acme rue haute 3, 1000 bruxelles",
        name: "elise", barcode: "cust007",
    }), `customer: ${JSON.stringify(partner(7))}`);
    check(partner(8).text === "marc", `separators only: ${partner(8).text}`);
    write({ "res.partner": [{ id: 7, name: "Élise", barcode: "CUST008" }] });
    check(partner(7).barcode === "cust008", "barcode not updated");
    write({}, { "res.partner": [7, 8] });
    check(db.selectValue("SELECT count(*) FROM partner_search") === 0, "deleted customer still indexed");

    // The products of a category, as the product screen lists them
    const { listProducts } = await import("/pos/storage/worker/catalog.js");
    model("product.template", { pos_categ_ids: { type: "many2many" }, is_favorite: { type: "boolean" },
        pos_sequence: { type: "integer" }, active: { type: "boolean" }, available_in_pos: { type: "boolean" } });
    const listed = (id, name, pos_categ_ids, values) => (
        { id, name, pos_categ_ids, pos_sequence: 5, active: true, available_in_pos: true, ...values });
    write({}, { "product.template": [2] });
    write({ "product.template": [
        listed(30, "Zoé", [3]), listed(31, "Éclair", [3, 7]), listed(32, "Favorite", [3], { is_favorite: true }),
        listed(33, "First", [3], { pos_sequence: 1 }), listed(34, "Archived", [3], { active: false }),
        listed(35, "Other", [7]), listed(36, "Alone", []),
    ] });
    const list = (groups, limit = 100, params = {}) => {
        const result = listProducts(db, { groups, limit, ...params });
        return result.groups.map(({ ids, hidden, more }) => `${ids}|${hidden}|${more}`).join(" ");
    };
    const checkList = (result, expected) => check(result === expected, `listed: ${result} instead of ${expected}`);
    checkList(list([[3]]), "32,33,34,31,30|34|false");
    // A product hidden does not count in the limit; one of two categories is listed once
    checkList(list([[3]], 3), "32,33,34,31|34|true");
    checkList(list([[3, 7]], 5), "32,33,34,31,35,30|34|false");
    checkList(list([[7], [99], null], 2), "31,35||false ||false 32,33||true");
    checkList(list([[3]], 100, { excluded: [33], available: [7], special: [30] }), "32,33,34,31,30|32,33,34|false");
    check(listProducts(db, { groups: [], limit: 1 }).categories.join() === "3,7", "categories");
    // The links follow the changes: a category left, a product deleted
    write({ "product.template": [{ id: 31, pos_categ_ids: [7] }] }, { "product.template": [35] });
    checkList(list([[3], [7]]), "32,33,34,30|34|false 31||false");
    write({}, { "product.template": [30, 31, 32, 33, 34, 36] });
    check(db.selectValue("SELECT count(*) FROM pos_category_products") === 0, "links left");

    // The search: the same products, in the same order, as getProductsBySearchWord in memory
    const { searchProducts } = await import("/pos/storage/worker/search.js");
    // [id, name, barcode]; their text: the name, then the barcode
    const products = [
        [10, "cafe noir", "4006"],
        [11, "le cafe"],
        [12, "decafeine"],
        [13, "the", "0cafe1"], // only in its barcode
        [14, "cafe noir"], // same name as 10
        [15, 'a%b"c_d'],
        [16, "ca"],
    ].map(([id, name, barcode]) => [id, name, barcode ? `${name} ${barcode}` : name, barcode]);
    write({ "product.template": products.map(([id, name, , barcode]) => (
        { id, name, barcode: barcode || false, product_variant_ids: [] }
    )) });
    // getProductsBySearchWord: the word in the text; its place in the name, absent last,
    // then the name (and the order of the products, by id here)
    const inMemory = (query) => products
        .filter(([, , text]) => text.includes(query))
        .map(([id, name]) => ({ id, name, index: name.indexOf(query) }))
        .sort((a, b) => (a.index === -1) - (b.index === -1) || a.index - b.index ||
            (a.name === b.name ? a.id - b.id : a.name > b.name ? 1 : -1))
        .map(({ id }) => id);
    for (const query of ["caf", "cafe", "e", "ca", "noir 4", '%b"', "%", "_", '"', "xyz", "the 0"]) {
        const ids = searchProducts(db, { query });
        check(JSON.stringify(ids) === JSON.stringify(inMemory(query)),
            `"${query}": ${JSON.stringify(ids)} instead of ${JSON.stringify(inMemory(query))}`);
    }
    check(searchProducts(db, { query: "" }).length === 0, "empty query");

    // The customers of the list without a word: as first written, an update keeps the place
    const { listPartners } = await import("/pos/storage/worker/search.js");
    write({ "res.partner": [{ id: 42, name: "Zoé" }, { id: 41, name: "Alain" }, { id: 43, name: "Marc" }] });
    write({ "res.partner": [{ id: 42, name: "Zoé B" }] });
    const listedPartners = (limit) => listPartners(db, { limit }).map(({ id, name }) => `${id} ${name}`).join();
    check(listedPartners(2) === "42 Zoé B,41 Alain" && listedPartners(9) === "42 Zoé B,41 Alain,43 Marc",
        `list: ${listedPartners(9)}`);
    write({}, { "res.partner": [41, 42, 43] });

    // The customers, as the customer list finds them; the page builds the query
    const { searchPartners } = await import("/pos/storage/worker/search.js");
    write({ "res.partner": [
        { id: 20, name: "dupont marie", barcode: "c020", phone: "+32 478 12 34 56", address: "rue haute 3" },
        { id: 21, name: "marie dupuis", barcode: "c021", address: "rue basse" },
        { id: 22, name: "alain", barcode: "c022", parent_name: "dupont&co" },
        { id: 23, name: "du", barcode: "c023" },
    ] });
    const customers = (pattern, parts, barcode, limit) => {
        const { ids, rows, more } = searchPartners(db, { pattern, parts, barcode, limit });
        check(JSON.stringify(rows.map((row) => row.id)) === JSON.stringify(ids), `rows: ${ids}`);
        return [ids.join(), more];
    };
    const same = (actual, expected, what) =>
        check(JSON.stringify(actual) === JSON.stringify(expected), `${what}: ${JSON.stringify(actual)}`);
    // The word early in the name first, then by name; the others after
    same(customers("dup", ["dup"], "dup"), ["20,21,22", false], "dup");
    same(customers("dup", ["dup"], "dup", 1), ["20", true], "limit");
    // An exact barcode: only its customer
    same(customers("c022", ["c022"], "c022"), ["22", false], "barcode");
    // A number, without its spaces (built by the page)
    same(customers("32478123456", ["32478123456"], "+32 478 12 34 56"), ["20", false], "phone");
    // "%" for anything
    same(customers("du.*rue", ["du", "rue"], "du%rue"), ["20,21", false], "wildcard");
    // Short: the whole table
    same(customers("du", ["du"], "du"), ["23,20,21,22", false], "short");
    check(searchPartners(db, { pattern: "x", parts: ["x"], barcode: "x" }).ids.length === 0, "nothing");
    check(db.selectValue("SELECT name FROM res_partner WHERE id = 20") === "dupont marie", "row");
    // A customer whose receivable account is not a trade one: never shown, as in the list
    model("account.account", { non_trade: { type: "boolean" } });
    model("res.partner", { property_account_receivable_id: { type: "many2one" } });
    write({
        "account.account": [{ id: 1, non_trade: true }, { id: 2, non_trade: false }],
        "res.partner": [
            { id: 20, property_account_receivable_id: 1 },
            { id: 21, property_account_receivable_id: 2 },
        ],
    });
    same(customers("dup", ["dup"], "dup"), ["21,22", false], "non-trade");
    same(customers("c020", ["c020"], "c020"), ["", false], "non-trade, by barcode");
    let refused = false;
    try {
        searchProducts(db, {});
    } catch (error) {
        refused = error.code === "bad_request";
    }
    check(refused, "a search without query not refused");

    db.close();
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""


ORDERS_IN_POS_JS = """
// The real PoS in "new" mode: the changes of an order reach the local database
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
    for (let wait = 0; !window.posmodel; wait += 100) {
        check(wait < 30000, "the PoS did not load");
        await sleep(100);
    }
    const storage = await posmodel.data.storage;
    check(storage && (await posmodel.data.storageTables), "no storage, or no tables");
    const rows = async () => (await storage.request("status")).rows;
    const before = await rows();

    // A new order with two lines: written WRITE_DELAY ms later
    const order = posmodel.addNewOrder();
    const products = posmodel.models["product.template"].getAll().filter((p) => p.available_in_pos);
    await posmodel.addLineToCurrentOrder({ product_tmpl_id: products[0] }, {}, false);
    await posmodel.addLineToCurrentOrder({ product_tmpl_id: products[1] }, {}, false);
    await sleep(800);
    let after = await rows();
    check(after.pos_order === before.pos_order + 1, `orders: ${before.pos_order} -> ${after.pos_order}`);
    check(after.pos_order_line === before.pos_order_line + 2, `lines: ${before.pos_order_line} -> ${after.pos_order_line}`);

    // A line removed: deleted
    order.removeOrderline(order.lines[0]);
    await sleep(800);
    after = await rows();
    check(after.pos_order_line === before.pos_order_line + 1, `after removal: ${after.pos_order_line}`);

    // A forced write: everything now, and the caller gets what was written
    const written = await posmodel.data.synchronizeLocalDataInIndexedDB();
    check(written["pos.order"]?.some((record) => record.uuid === order.uuid), `forced: ${Object.keys(written)}`);
    console.log("test successful");
})().catch((error) => console.error(error.message));
"""
