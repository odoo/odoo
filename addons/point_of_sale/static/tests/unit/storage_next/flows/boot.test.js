import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import { deepImmutable } from "@point_of_sale/app/models/related_models/utils";
import { isServerModel, ServerCache } from "@point_of_sale/app/storage_next/flows/boot";

describe.current.tags("headless");

const PRODUCT_FIELDS = { "product.product": { id: { type: "integer" }, name: { type: "char" } } };

/** A storage client answering from these handlers, which records the requests */
function fakeStorage(handlers = {}) {
    const requests = [];
    return {
        requests,
        async request(type, payload) {
            requests.push([type, payload]);
            return handlers[type] ? handlers[type](payload) : {};
        },
    };
}

test("the records created by the register are not server data", () => {
    expect(isServerModel("product.product")).toBe(true);
    expect(isServerModel("pos.order")).toBe(false);
    expect(isServerModel("pos.order.line")).toBe(false);
});

test("the server data read back keeps its id and write_date, even when the fields do not list them", async () => {
    const storage = fakeStorage({
        read_records: () => ({
            // As product.template.attribute.line: "id" is not among its fields
            "product.template.attribute.line": [
                { id: 353, name: "Size", create_variant: 1, write_date: "2026-12-01 10:00:00" },
            ],
            "ir.ui.view": [{ id: "b8b2d5aa", arch: "<t/>" }],
        }),
    });
    const cache = new ServerCache({ storage: Promise.resolve(storage), getRelations: () => ({}) });
    const records = await cache.read({
        "product.template.attribute.line": {
            relations: {
                name: { type: "char" },
                create_variant: { type: "boolean" },
            },
        },
        "ir.ui.view": { relations: { arch: { type: "text" } } },
        "pos.order": { relations: {} },
    });
    expect(records).toEqual({
        "product.template.attribute.line": [
            { id: 353, name: "Size", create_variant: true, write_date: "2026-12-01 10:00:00" },
        ],
        "ir.ui.view": [{ id: "b8b2d5aa", arch: "<t/>" }],
    });
    // The orders are read by flows/orders.js
    expect(storage.requests).toEqual([
        ["read_records", { models: ["product.template.attribute.line", "ir.ui.view"] }],
    ]);
});

test("nothing is read nor written without storage", async () => {
    const cache = new ServerCache({ storage: Promise.resolve(null), getRelations: () => ({}) });
    expect(await cache.read({ "product.product": { relations: {} } })).toEqual({});
    await cache.write({ "product.product": [{ id: 1 }] });
});

test("the server records are written, with their tables created once", async () => {
    const storage = fakeStorage();
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => ({
            "product.product": { id: { type: "integer" }, name: { type: "char" } },
            "pos.order": { uuid: { type: "char" } },
        }),
    });
    await cache.write({
        "product.product": [{ id: 1, name: "Desk" }],
        "pos.order": [{ uuid: "a" }],
        // No fields known for this model: not kept
        "unknown.model": [{ id: 1 }],
        "pos.category": [],
    });
    await cache.write({ "product.product": [{ id: 2, name: "Chair" }] });
    expect(storage.requests).toEqual([
        [
            "sync_models",
            {
                models: [
                    {
                        name: "product.product",
                        key: "id",
                        // write_date even when the model does not list it (see SERVER_COLUMNS)
                        fields: {
                            id: { type: "integer" },
                            write_date: { type: "datetime" },
                            __extra: { type: "text" },
                            name: { type: "char" },
                        },
                    },
                ],
            },
        ],
        [
            "write_records",
            { writes: { "product.product": [{ id: 1, name: "Desk" }] }, deletes: {} },
        ],
        [
            "write_records",
            { writes: { "product.product": [{ id: 2, name: "Chair" }] }, deletes: {} },
        ],
    ]);
});

test("the raw values of a record in memory are written as plain values", async () => {
    const storage = fakeStorage();
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    // As record.raw: a read-only proxy, which postMessage cannot copy
    const raw = deepImmutable({ id: 1, name: "Desk", tag_ids: new Set([3]) }, "read-only", (v) =>
        v instanceof Set ? Array.from(v) : v
    );
    await cache.write({ "product.product": [raw] });
    const [, request] = storage.requests.find(([type]) => type === "write_records");
    const [record] = request.writes["product.product"];
    expect(record).toEqual({ id: 1, name: "Desk", tag_ids: [3] });
    expect(() => structuredClone(record)).not.toThrow();
});

test("the records removed on the server are deleted, not those of the orders", async () => {
    const storage = fakeStorage();
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    await cache.delete("product.product", [4, 5]);
    await cache.delete("pos.order", ["a"]);
    await cache.delete("product.product", []);
    // No fields known for this model, so no table: nothing to delete
    await cache.delete("unknown.model", [1]);
    expect(storage.requests.filter(([type]) => type === "write_records")).toEqual([
        ["write_records", { writes: {}, deletes: { "product.product": [4, 5] } }],
    ]);
});

test("a failed write is logged, never thrown, and the next ones still run", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    let calls = 0;
    const storage = fakeStorage({
        write_records: () => {
            if (!calls++) {
                throw new Error("disk full");
            }
            return {};
        },
    });
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    await cache.delete("product.product", [1]);
    await cache.delete("product.product", [2]);
    expect.verifySteps(["[PoS storage: new] The server data could not be kept locally:"]);
    expect(storage.requests.filter(([type]) => type === "write_records").length).toBe(2);
});

/** Models of the PoS, as far as the cache uses them: records and their events */
function fakeModels(records) {
    const listeners = {};
    const models = {};
    for (const [name, list] of Object.entries(records)) {
        const byId = new Map(list.map((raw) => [raw.id, { id: raw.id, raw }]));
        models[name] = {
            byId,
            get: (id) => byId.get(id),
            addEventListener: (event, callback) => {
                (listeners[`${name}/${event}`] ||= []).push(callback);
            },
        };
    }
    const trigger = (name, event, payload) =>
        (listeners[`${name}/${event}`] || []).forEach((callback) => callback(payload));
    return { models, trigger };
}

/** A cache that follows these records in memory, and its writes */
function followedCache(records, relations, isLoading) {
    const storage = fakeStorage();
    const { models, trigger } = fakeModels(records);
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => relations,
        delay: 300,
    });
    cache.follow(models, isLoading);
    const writes = () => storage.requests.filter(([type]) => type === "write_records");
    return { cache, models, trigger, writes };
}

test("the server records changed in memory are written by batches", async () => {
    const { models, trigger, writes } = followedCache(
        { "product.product": [{ id: 1, name: "Desk", tag_ids: new Set([3]) }] },
        PRODUCT_FIELDS
    );
    trigger("product.product", "update", { id: 1, fields: ["name"] });
    models["product.product"].byId.get(1).raw.name = "Big desk";
    await advanceTime(200);
    trigger("product.product", "update", { id: 1, fields: ["name"] });
    await advanceTime(200);
    expect(writes()).toEqual([]);
    await advanceTime(100);
    expect(writes()).toEqual([
        [
            "write_records",
            {
                writes: { "product.product": [{ id: 1, name: "Big desk", tag_ids: [3] }] },
                deletes: {},
            },
        ],
    ]);
});

test("a server record deleted from memory is deleted, the last event wins", async () => {
    const { trigger, writes } = followedCache(
        { "product.product": [{ id: 1, name: "Desk" }] },
        PRODUCT_FIELDS
    );
    trigger("product.product", "update", { id: 1 });
    trigger("product.product", "delete", { key: 1, id: 1 });
    await advanceTime(300);
    expect(writes()).toEqual([
        ["write_records", { writes: {}, deletes: { "product.product": [1] } }],
    ]);
});

test("what comes from the cache is not written again", async () => {
    let loading = true;
    const { trigger, writes } = followedCache(
        { "product.product": [{ id: 1, name: "Desk" }] },
        PRODUCT_FIELDS,
        () => loading
    );
    trigger("product.product", "update", { id: 1 });
    trigger("product.product", "delete", { id: 1 });
    await advanceTime(300);
    expect(writes()).toEqual([]);
    loading = false;
    trigger("product.product", "update", { id: 1 });
    await advanceTime(300);
    expect(writes().length).toBe(1);
});

test("a record received from the server is written once", async () => {
    const relations = {
        "product.product": {
            id: { type: "integer" },
            name: { type: "char" },
            tag_ids: { type: "many2many" },
            note: { type: "char" },
        },
    };
    const { cache, models, trigger, writes } = followedCache(
        { "product.product": [{ id: 1, name: "Desk", tag_ids: new Set([3]), note: undefined }] },
        relations
    );
    const received = { id: 1, name: "Desk", tag_ids: [3], note: false };
    // Written, then loaded in memory, which tells it changed; or the other way round
    await cache.write({ "product.product": [received] });
    trigger("product.product", "update", { id: 1 });
    await advanceTime(300);
    expect(writes().length).toBe(1);
    trigger("product.product", "update", { id: 1 });
    await cache.write({ "product.product": [received] });
    await advanceTime(300);
    expect(writes().length).toBe(2);

    // Changed since in memory: written again
    await cache.write({ "product.product": [received] });
    models["product.product"].byId.get(1).raw.name = "Big desk";
    trigger("product.product", "update", { id: 1 });
    await advanceTime(300);
    expect(writes().at(-1)[1].writes["product.product"][0].name).toBe("Big desk");
    expect(writes().length).toBe(4);

    // Only a part of the record was received: the rest may have changed too
    await cache.write({ "product.product": [{ id: 1, name: "Big desk" }] });
    trigger("product.product", "update", { id: 1 });
    await advanceTime(300);
    expect(writes().length).toBe(6);

    // Forgotten after the flush: the same values later are written
    trigger("product.product", "update", { id: 1 });
    await advanceTime(300);
    expect(writes().length).toBe(7);
});

test("the records of the orders are not followed", async () => {
    const { trigger, writes } = followedCache(
        { "pos.order": [{ id: 1, uuid: "a" }] },
        { "pos.order": { uuid: { type: "char" } } }
    );
    trigger("pos.order", "update", { id: 1 });
    await advanceTime(300);
    expect(writes()).toEqual([]);
});

test("the cache tells when the data of the start is written", async () => {
    let release;
    const storage = fakeStorage({
        write_records: () => new Promise((resolve) => (release = resolve)),
    });
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    const written = cache.write({ "product.product": [{ id: 1, name: "Desk" }] });
    cache.follow(fakeModels({ "product.product": [] }).models);
    await tick();
    expect(cache.booted).toBe(false);
    release({});
    await written;
    await tick();
    expect(cache.booted).toBe(true);
});

test("the cache knows it lacks records once a write failed", async () => {
    patch(console, { warn: () => {} });
    const storage = fakeStorage({
        write_records: () => {
            throw new Error("disk full");
        },
    });
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    expect(cache.incomplete).toBe(false);
    await cache.write({ "product.product": [{ id: 1, name: "Desk" }] });
    expect(cache.incomplete).toBe(true);
});

test("the cache is reliable once written, or from the start when it kept records", async () => {
    let write;
    const createCache = (rows) =>
        new ServerCache({
            storage: Promise.resolve(
                fakeStorage({
                    read_records: () => ({ "product.product": rows }),
                    write_records: () => new Promise((resolve) => (write = resolve)),
                    find_records: ({ requests }) => {
                        expect.step("find_records");
                        return requests.map(() => [{ id: 1, name: "Desk" }]);
                    },
                })
            ),
            getRelations: () => PRODUCT_FIELDS,
        });
    const params = { "product.product": { relations: PRODUCT_FIELDS["product.product"] } };

    // First start: a whole catalog to write
    const cold = createCache([]);
    await cold.read(params);
    expect(cold.isReliable).toBe(false);
    cold.booted = true;
    expect(cold.isReliable).toBe(true);
    cold.incomplete = true;
    expect(cold.isReliable).toBe(false);

    // Next start: only what changed is written, then the records are found
    const warm = createCache([{ id: 1, name: "Desk" }]);
    await warm.read(params);
    expect(warm.isReliable).toBe(true);
    warm.write({ "product.product": [{ id: 1, name: "Desk" }] });
    const found = warm.find([{ model: "product.product", field: "id", values: [1] }]);
    await tick();
    expect.verifySteps([]);
    write({});
    expect(await found).toEqual([[{ id: 1, name: "Desk" }]]);
    expect.verifySteps(["find_records"]);
});

test("a record the server sends without an id gets one, the same in memory", async () => {
    const storage = fakeStorage();
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => ({ "ir.ui.view": { key: { type: "char" } } }),
    });
    const template = { key: "point_of_sale.pos_order_receipt" };
    const written = cache.write({ "ir.ui.view": [template] });
    // At once: the PoS loads this record in memory right after
    expect(typeof template.id).toBe("string");
    await written;
    const [, { writes }] = storage.requests.find(([type]) => type === "write_records");
    expect(writes["ir.ui.view"][0].id).toBe(template.id);
});
