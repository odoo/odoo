import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import {
    deserializeRecord,
    encodeJsonTexts,
    getOrderModels,
    ORDER_MODELS,
    OrderStorage,
    prepareOrderTables,
    readOrderData,
    serializeRecord,
    UI_STATE_COLUMN,
    RETRY_DELAY,
    WRITE_DELAY,
} from "@point_of_sale/app/storage_next/flows/orders";

describe.current.tags("headless");

// As the server announces them, with more than the type
const RELATIONS = {
    "pos.order": {
        uuid: { name: "uuid", type: "char", compute: false },
        amount_total: { name: "amount_total", type: "monetary", compute: false },
        lines: {
            name: "lines",
            type: "one2many",
            relation: "pos.order.line",
            inverse_name: "order_id",
        },
    },
    "pos.order.line": {
        uuid: { name: "uuid", type: "char" },
        qty: { name: "qty", type: "float" },
    },
    "product.attribute.custom.value": {
        uuid: { name: "uuid", type: "char" },
        custom_value: { name: "custom_value", type: "char" },
    },
    // Not a model of the orders
    "product.product": { id: { name: "id", type: "integer" } },
};

test("the tables of the order models, from the fields the server announces", () => {
    expect(getOrderModels(RELATIONS)).toEqual([
        {
            name: "pos.order",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                amount_total: { type: "monetary" },
                lines: { type: "one2many" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        {
            name: "pos.order.line",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                qty: { type: "float" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        {
            name: "product.attribute.custom.value",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                custom_value: { type: "char" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        // pos.payment, pos.prep.order and pos.prep.line: not sent by the server, left out
    ]);
});

test("sent to the worker as one sync_models request", async () => {
    const storage = {
        request: async (op, data) => {
            expect.step(`${op}: ${data.models.map((model) => model.name).join(", ")}`);
            return [];
        },
    };
    await prepareOrderTables(storage, RELATIONS);
    expect.verifySteps(["sync_models: pos.order, pos.order.line, product.attribute.custom.value"]);
});

/** A model of the PoS, as OrderStorage uses it: records by id, and their events */
class FakeModel {
    constructor() {
        this.records = new Map();
        this.listeners = { create: [], update: [], delete: [] };
    }
    addEventListener(event, callback) {
        this.listeners[event].push(callback);
    }
    get(id) {
        return this.records.get(id);
    }
    getAll() {
        return [...this.records.values()];
    }
    create(record) {
        this.records.set(record.id, record);
        this.listeners.create.forEach((callback) => callback({ ids: [record.id] }));
        return record;
    }
    update(record) {
        this.listeners.update.forEach((callback) => callback({ id: record.id }));
    }
    delete(record) {
        this.records.delete(record.id);
        this.listeners.delete.forEach((callback) => callback({ id: record.id, key: record.uuid }));
    }
    /** As related_models once the record is synced: its id becomes the one of the server */
    sync(record, serverId) {
        this.records.delete(record.id);
        record.id = serverId;
        this.records.set(serverId, record);
        this.update(record);
    }
}

/** A record of the PoS, as far as the orders flow uses it: its values, raw ones, state of UI */
function makeRecord(id, values, uiState = null) {
    const record = { id, uuid: `uuid-${id}`, ...values };
    record.raw = { id, uuid: record.uuid, ...values.raw };
    record.serializeState = () => uiState;
    return record;
}

/** The order models, and a storage that records what it is asked to write */
function setup() {
    const models = Object.fromEntries(ORDER_MODELS.map(({ name }) => [name, new FakeModel()]));
    const storage = {
        request: async (op, { writes, deletes }) => {
            const summary = (changes, mapper) =>
                Object.entries(changes)
                    .map(([model, items]) => `${model}: ${items.map(mapper).join(" ")}`)
                    .join(", ");
            expect.step(
                `${op} | writes ${summary(writes, (record) => record.uuid)} | deletes ${summary(
                    deletes,
                    (uuid) => uuid
                )}`
            );
            return { written: 0, deleted: 0 };
        },
    };
    const orderStorage = new OrderStorage({
        models,
        ready: Promise.resolve(storage),
        getRelations: () => ({}),
    });
    orderStorage.start();
    return { models, orderStorage };
}

const draft = (id) => makeRecord(id, { finalized: false, isUnsyncedPaid: false, state: "draft" });

test("a burst of changes is one write, WRITE_DELAY ms after the last one", async () => {
    const { models } = setup();
    const order = models["pos.order"].create(draft(1));
    const line = models["pos.order.line"].create(makeRecord(10, { order_id: order }));
    await advanceTime(WRITE_DELAY - 1);
    models["pos.order.line"].update(line);
    await advanceTime(WRITE_DELAY - 1);
    expect.verifySteps([]);
    await advanceTime(1);
    await tick();
    expect.verifySteps([
        "write_records | writes pos.order: uuid-1, pos.order.line: uuid-10 | deletes ",
    ]);
});

test("a deleted record is deleted, a record created and deleted before a write is not sent", async () => {
    const { models } = setup();
    const order = models["pos.order"].create(draft(1));
    const kept = models["pos.order.line"].create(makeRecord(10, { order_id: order }));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([
        "write_records | writes pos.order: uuid-1, pos.order.line: uuid-10 | deletes ",
    ]);

    models["pos.order.line"].delete(kept);
    const brief = models["pos.order.line"].create(makeRecord(11, { order_id: order }));
    models["pos.order.line"].delete(brief);
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes  | deletes pos.order.line: uuid-10"]);
});

test("an order leaves the local database once finalized and synced, or cancelled; its records follow it", async () => {
    const { models } = setup();
    const unsyncedPaid = models["pos.order"].create(
        makeRecord(1, { finalized: true, isUnsyncedPaid: true, state: "paid" })
    );
    const synced = models["pos.order"].create(draft(2));
    const line = models["pos.order.line"].create(makeRecord(20, { order_id: synced }));
    const payment = models["pos.payment"].create(makeRecord(30, { pos_order_id: synced }));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([
        "write_records | writes pos.order: uuid-1 uuid-2, pos.order.line: uuid-20, pos.payment: uuid-30 | deletes ",
    ]);

    // Paid and synced: the order, its line and its payment leave
    Object.assign(synced, { finalized: true, isUnsyncedPaid: false, state: "paid" });
    models["pos.order"].update(synced);
    models["pos.order.line"].update(line);
    models["pos.payment"].update(payment);
    // Paid but not sent yet: kept, as a draft would be
    models["pos.order"].update(unsyncedPaid);
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([
        "write_records | writes pos.order: uuid-1 | deletes pos.order: uuid-2, pos.order.line: uuid-20, pos.payment: uuid-30",
    ]);

    // Cancelled from the start: never written, so nothing to delete either
    models["pos.order"].create(makeRecord(3, { state: "cancel" }));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([]);

    // Written, then cancelled: deleted
    const later = models["pos.order"].create(draft(4));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes pos.order: uuid-4 | deletes "]);
    later.state = "cancel";
    models["pos.order"].update(later);
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes  | deletes pos.order: uuid-4"]);
});

test("a synced order leaves the local database, though its id is now the one of the server", async () => {
    const { models } = setup();
    // Created by the register: its id in memory is its uuid
    const order = models["pos.order"].create(
        Object.assign(draft("x"), { id: "uuid-x", uuid: "uuid-x" })
    );
    const line = models["pos.order.line"].create(
        Object.assign(makeRecord("y", { order_id: order }), { id: "uuid-y", uuid: "uuid-y" })
    );
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([
        "write_records | writes pos.order: uuid-x, pos.order.line: uuid-y | deletes ",
    ]);

    // Paid and synced: the server gives them its ids
    Object.assign(order, { finalized: true, isUnsyncedPaid: false, state: "paid" });
    models["pos.order"].sync(order, 501);
    models["pos.order.line"].sync(line, 601);
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([
        "write_records | writes  | deletes pos.order: uuid-x, pos.order.line: uuid-y",
    ]);

    // Synced, then deleted from memory before the next write: deleted too
    const other = models["pos.order"].create(
        Object.assign(draft("z"), { id: "uuid-z", uuid: "uuid-z" })
    );
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes pos.order: uuid-z | deletes "]);
    models["pos.order"].sync(other, 502);
    models["pos.order"].delete(other);
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes  | deletes pos.order: uuid-z"]);
});

test("a record is written with its raw values and the state of its interface", () => {
    const record = makeRecord(
        5,
        { raw: { qty: 2, order_id: 1, tax_ids: new Set([3, 7]), note: { a: 1 } } },
        { selected: true }
    );
    expect(serializeRecord(record)).toEqual({
        id: 5,
        uuid: "uuid-5",
        qty: 2,
        order_id: 1,
        tax_ids: [3, 7],
        note: { a: 1 },
        [UI_STATE_COLUMN]: '{"selected":true}',
    });
    expect(serializeRecord(makeRecord(6, { raw: {} }))[UI_STATE_COLUMN]).toBe(null);
});

test("forced write: every record of the orders, now, and the caller waits for it", async () => {
    const { models, orderStorage } = setup();
    models["pos.order"].create(draft(1));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes pos.order: uuid-1 | deletes "]);

    // No event (e.g. only its state of interface changed): written anyway
    const written = await orderStorage.flushAll();
    expect(Object.keys(written)).toEqual(["pos.order"]);
    expect.verifySteps(["write_records | writes pos.order: uuid-1 | deletes "]);
});

test("a failed write is reported, and the next ones still go", async () => {
    const models = Object.fromEntries(ORDER_MODELS.map(({ name }) => [name, new FakeModel()]));
    let fail = true;
    const storage = {
        request: async () => {
            if (fail) {
                fail = false;
                throw new Error("worker gone");
            }
            expect.step("written");
        },
    };
    patch(console, { warn: (message) => expect.step(message) });
    const orderStorage = new OrderStorage({
        models,
        ready: Promise.resolve(storage),
        getRelations: () => ({}),
    });
    orderStorage.start();
    models["pos.order"].create(draft(1));
    await orderStorage.flush();
    models["pos.order"].create(draft(2));
    await orderStorage.flush();
    expect.verifySteps([
        "[PoS storage: new] The changes of the orders could not be written:",
        "written",
    ]);
});

test("the records of a failed write are tried again one by one, a refused one holds no other", async () => {
    patch(console, { warn: () => {} });
    const models = Object.fromEntries(ORDER_MODELS.map(({ name }) => [name, new FakeModel()]));
    const storage = {
        request: async (op, { writes, deletes }) => {
            const uuids = (writes["pos.order"] || []).map((order) => order.uuid);
            if (uuids.includes("uuid-1")) {
                throw new Error("refused");
            }
            expect.step(`writes ${uuids} deletes ${deletes["pos.order"] || ""}`);
        },
    };
    const orderStorage = new OrderStorage({
        models,
        ready: Promise.resolve(storage),
        getRelations: () => ({}),
    });
    orderStorage.start();
    models["pos.order"].create(draft(1));
    models["pos.order"].create(draft(2));
    await orderStorage.flush();
    expect.verifySteps([]);
    await advanceTime(RETRY_DELAY);
    await orderStorage.flush();
    expect.verifySteps(["writes uuid-2 deletes "]);
});

test("a row is converted back to the raw values of the record, from the type of each field", () => {
    const fields = {
        uuid: { type: "char" },
        is_tipped: { type: "boolean" },
        is_invoiced: { type: "boolean" },
        partner_id: { type: "many2one" },
        note: { type: "char" },
        lines: { type: "one2many" },
        tax_ids: { type: "many2many" },
        amount_total: { type: "monetary" },
    };
    const row = {
        uuid: "a",
        is_tipped: 1,
        is_invoiced: null,
        partner_id: null,
        note: null,
        lines: "[3,7]",
        tax_ids: null,
        amount_total: 5.5,
        gone_field: "x",
        [UI_STATE_COLUMN]: '{"selected":true}',
    };
    expect(deserializeRecord(row, fields)).toEqual({
        uuid: "a",
        is_tipped: true,
        is_invoiced: false,
        partner_id: false,
        note: false,
        lines: [3, 7],
        tax_ids: [],
        amount_total: 5.5,
        // As the PoS restores it (Base.restoreState)
        JSONuiState: '{"selected":true}',
    });
    expect(deserializeRecord({ uuid: "b", [UI_STATE_COLUMN]: null }, fields)).toEqual({
        uuid: "b",
    });
});

test("read once at start, for the order models the server sent", async () => {
    const storage = {
        request: async (op, { models }) => {
            expect.step(`${op}: ${models.join(", ")}`);
            return { "pos.order": [{ uuid: "a", amount_total: 1 }], "pos.order.line": [] };
        },
    };
    const relations = {
        "pos.order": { uuid: { type: "char" }, amount_total: { type: "monetary" } },
        "pos.order.line": { uuid: { type: "char" } },
    };
    expect(await readOrderData(storage, relations)).toEqual({
        "pos.order": [{ uuid: "a", amount_total: 1 }],
        "pos.order.line": [],
    });
    expect.verifySteps(["read_records: pos.order, pos.order.line"]);
});

test("reloaded records are not written again, but can be deleted", async () => {
    const { models, orderStorage } = setup();
    const data = {
        "pos.order": [{ id: 1, uuid: "uuid-1" }],
        "pos.order.line": [{ id: 10, uuid: "uuid-10" }],
    };
    await orderStorage.load(data, async () => {
        // As the PoS does when it loads them: create events
        const order = models["pos.order"].create(draft(1));
        models["pos.order.line"].create(makeRecord(10, { order_id: order }));
    });
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps([]);

    // Their uuid is known: deleted from the local database once removed
    models["pos.order.line"].delete(models["pos.order.line"].get(10));
    await advanceTime(WRITE_DELAY);
    await tick();
    expect.verifySteps(["write_records | writes  | deletes pos.order.line: uuid-10"]);
});

test("a json field that holds text comes back as it was", () => {
    const fields = { uuid: { type: "char" }, receipt: { type: "json" } };
    for (const receipt of ["APPROVED 12.50", '{"order":1}', "12"]) {
        const writes = { "pos.payment": [{ uuid: "a", receipt }] };
        const [row] = encodeJsonTexts(writes, { "pos.payment": fields })["pos.payment"];
        expect(deserializeRecord(row, fields)).toEqual({ uuid: "a", receipt });
    }
    // Written as it was, before: not JSON, and the other records still load
    expect(deserializeRecord({ receipt: "APPROVED" }, fields)).toEqual({ receipt: "APPROVED" });
});

test("the cashier is told when a write failed again, or the worker stopped", async () => {
    patch(console, { warn: () => {} });
    const models = Object.fromEntries(ORDER_MODELS.map(({ name }) => [name, new FakeModel()]));
    let error = new Error("disk full");
    const orderStorage = new OrderStorage({
        models,
        ready: Promise.resolve({
            request: async () => {
                throw error;
            },
        }),
        getRelations: () => ({}),
        onNotKept: () => expect.step("not kept"),
    });
    orderStorage.start();
    models["pos.order"].create(draft(1));
    await orderStorage.flush();
    expect.verifySteps([]);
    await advanceTime(RETRY_DELAY);
    await orderStorage.flush();
    expect.verifySteps(["not kept"]);
    error = Object.assign(new Error("stopped"), { code: "worker_failed" });
    models["pos.order"].create(draft(2));
    await orderStorage.flush();
    expect.verifySteps(["not kept"]);
});
