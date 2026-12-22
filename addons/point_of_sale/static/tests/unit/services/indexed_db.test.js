import { advanceTime, afterEach, expect, test, waitUntil } from "@odoo/hoot";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import IndexedDB from "@point_of_sale/app/models/utils/indexed_db";

const openedDbNames = new Set();

function uniqueDbName() {
    const name = `pos_test_indexeddb_${Date.now()}_${Math.random().toString(36).slice(2)}`;
    openedDbNames.add(name);
    return name;
}

function openDB(dbName, dbStores) {
    return new Promise((resolve) => {
        const instance = new IndexedDB(dbName, false, dbStores, () => resolve(instance));
    });
}

function deleteDB(dbName) {
    return new Promise((resolve) => {
        const request = indexedDB.deleteDatabase(dbName);
        request.onsuccess = () => resolve();
        request.onerror = () => resolve();
        request.onblocked = () => resolve();
    });
}

afterEach(async () => {
    for (const dbName of openedDbNames) {
        await deleteDB(dbName);
    }
    openedDbNames.clear();
});

test("creates object stores that are declared but missing", async () => {
    const dbName = uniqueDbName();
    const db = await openDB(dbName, [
        ["id", "pos.category"],
        ["id", "pos.order"],
    ]);

    expect(Array.from(db.db.objectStoreNames)).toInclude("pos.category");
    expect(Array.from(db.db.objectStoreNames)).toInclude("pos.order");

    db.db.close();
});

test("drops object stores that are no longer expected (ex: module uninstalled)", async () => {
    const dbName = uniqueDbName();

    const first = await openDB(dbName, [
        ["id", "pos.category"],
        ["id", "obox.obox"],
    ]);
    expect(Array.from(first.db.objectStoreNames)).toInclude("obox.obox");
    first.db.close();

    const second = await openDB(dbName, [["id", "pos.category"]]);

    expect(Array.from(second.db.objectStoreNames)).toInclude("pos.category");
    expect(Array.from(second.db.objectStoreNames)).not.toInclude("obox.obox");

    second.db.close();
});

test("keeps unrelated stores untouched when dropping a stale one", async () => {
    const dbName = uniqueDbName();

    const first = await openDB(dbName, [
        ["id", "pos.category"],
        ["id", "obox.obox"],
    ]);
    await new Promise((resolve, reject) => {
        const tx = first.db.transaction(["pos.category"], "readwrite");
        tx.objectStore("pos.category").put({ id: 1, name: "Kept" });
        tx.oncomplete = resolve;
        tx.onerror = () => reject(tx.error);
    });
    first.db.close();

    const second = await openDB(dbName, [["id", "pos.category"]]);
    const records = await new Promise((resolve, reject) => {
        const tx = second.db.transaction(["pos.category"], "readonly");
        const request = tx.objectStore("pos.category").getAll();
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });

    expect(records.length).toBe(1);
    expect(records[0].name).toBe("Kept");

    second.db.close();
});

test("stores plain and proxied records and deletes them", async () => {
    const dbName = uniqueDbName();
    const db = await openDB(dbName, [["id", "pos.category"]]);

    const plain = { id: 1, name: "Plain" };
    const proxied = new Proxy({ id: 2, name: "Proxied", nested: { count: 3 } }, {});
    await db.create("pos.category", [plain, proxied]);

    const stored = await db.readAll(["pos.category"]);
    expect(stored["pos.category"]).toEqual([
        { id: 1, name: "Plain" },
        { id: 2, name: "Proxied", nested: { count: 3 } },
    ]);

    await db.delete("pos.category", [1]);
    const remaining = await db.readAll(["pos.category"]);
    expect(remaining["pos.category"]).toEqual([{ id: 2, name: "Proxied", nested: { count: 3 } }]);

    db.db.close();
});

test("writes settle once committed and report their failures", async () => {
    const db = await openDB(uniqueDbName(), [["uuid", "pos.order"]]);

    expect(await db.create("pos.order", [{ uuid: "order-1" }])).toBe(true);
    // Without the key of the store
    expect(await db.create("pos.order", [{ id: 2 }])).toBe(false);

    const data = await db.readAll(["pos.order"]);
    expect(data["pos.order"]).toEqual([{ uuid: "order-1" }]);

    db.db.close();
});

test("reads keys and records by keys", async () => {
    const db = await openDB(uniqueDbName(), [["uuid", "pos.order"]]);
    const order1 = { uuid: "order-1", state: "paid" };
    const order2 = { uuid: "order-2", state: "draft" };
    await db.create("pos.order", [order1, order2]);

    const keys = await db.readAllKeys(["pos.order"]);
    expect(keys["pos.order"]).toEqual(["order-1", "order-2"]);

    const records = await db.readByKeys("pos.order", ["order-1", "missing"]);
    expect(records).toEqual({ "order-1": order1, missing: undefined });

    db.db.close();
});

test("reads by keys that fail or stay blocked resolve to false", async () => {
    const db = await openDB(uniqueDbName(), [["uuid", "pos.order"]]);
    await db.create("pos.order", [{ uuid: "order-1" }]);

    const failedRead = db.readByKeys("pos.order", ["order-1"]);
    db.activeTransactions.forEach((transaction) => transaction.abort());
    expect(await failedRead).toBe(false);

    const blockingWrite = db.db.transaction(["pos.order"], "readwrite");
    const keepOpen = () => {
        blockingWrite.objectStore("pos.order").get("order-1").onsuccess = keepOpen;
    };
    keepOpen();
    const blockedReads = Promise.all([
        db.readAllKeys(["pos.order"]),
        db.readByKeys("pos.order", ["order-1"]),
    ]);
    await advanceTime(5000);
    expect(await blockedReads).toEqual([false, false]);
    expect(db.activeTransactions.size).toBe(0);

    blockingWrite.abort();
    expect(await db.create("pos.order", [{ uuid: "order-2" }])).toBe(true);

    db.db.close();
});

test("a failed reconnection is tried again on the next write", async () => {
    patchWithCleanup(console, { error: () => {} });
    const dbName = uniqueDbName();
    const stores = [
        ["id", "pos.category"],
        ["uuid", "pos.order"],
    ];
    const orders = [{ uuid: "order-1" }];
    const first = await openDB(dbName, stores.slice(0, 1));
    first.db.close();
    // The missing store upgrades the database to version 2
    const db = await openDB(dbName, stores);
    db.db.close();

    // The browser refuses to open an older version
    db.dbVersion = 1;
    expect(await db.create("pos.order", orders)).toBe(false);
    await advanceTime(3000);
    // Openings are queued: once this one is done, the reconnection has failed
    const other = await openDB(dbName, stores);
    other.db.close();
    expect(db.db).toBe(null);

    db.dbVersion = 2;
    expect(await db.create("pos.order", orders)).toBe(false);
    await advanceTime(3000);
    await waitUntil(() => db.db);
    expect(await db.create("pos.order", orders)).toBe(true);

    db.db.close();
});
