import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { deepImmutable } from "@point_of_sale/app/models/related_models/utils";
import {
    isServerModel,
    ServerCache,
    toCachedIds,
} from "@point_of_sale/app/storage_next/flows/boot";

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

test("the cached ids as the server expects them", () => {
    expect(
        toCachedIds({
            "product.product": [
                [3, "2026-12-01 10:00:00"],
                ["text-id", "2026-12-01 10:00:00"],
            ],
        })
    ).toEqual({ "product.product": { 3: Date.UTC(2026, 11, 1, 10) / 1000 } });
});

test("a record without write_date is cached as of now", () => {
    patch(Date, { now: () => 1_000_000 });
    expect(toCachedIds({ "pos.category": [[1, null]] })).toEqual({
        "pos.category": { 1: 1000 },
    });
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
    expect(await cache.ids(["product.product"])).toEqual({});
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

test("the cached ids wait for the writes in progress", async () => {
    let release;
    const storage = fakeStorage({
        write_records: () => new Promise((resolve) => (release = resolve)),
        read_ids: () => ({ "product.product": [[1, null]] }),
    });
    const cache = new ServerCache({
        storage: Promise.resolve(storage),
        getRelations: () => PRODUCT_FIELDS,
    });
    cache.delete("product.product", [2]);
    const ids = cache.ids(["product.product", "pos.order"]);
    for (let i = 0; i < 5; i++) {
        await Promise.resolve();
    }
    expect(storage.requests.map(([type]) => type)).toEqual(["sync_models", "write_records"]);
    release({});
    expect(Object.keys((await ids)["product.product"])).toEqual(["1"]);
    expect(storage.requests.at(-1)).toEqual(["read_ids", { models: ["product.product"] }]);
});
