import { describe, expect, test } from "@odoo/hoot";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import {
    afterFailedReplay,
    fromOutboxRow,
    MAX_TRIES,
    Outbox,
    toOutboxRow,
} from "@point_of_sale/app/storage_next/flows/outbox";

const { DateTime } = luxon;

describe.current.tags("headless");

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

/** An entry of network.unsyncData, as execute queues it */
function entry(uuid, call = {}, tries = 1) {
    return {
        args: [
            {
                type: "write",
                model: "res.partner",
                ids: [7],
                values: { name: "A" },
                queue: true,
                ...call,
            },
        ],
        date: DateTime.fromISO("2026-12-23T10:00:00.000Z"),
        try: tries,
        uuid,
    };
}

const writes = (storage) => storage.requests.filter(([type]) => type === "write_records");

test("an entry of the queue as a row of the outbox, and back", () => {
    const row = toOutboxRow(entry("e1"), 3);
    expect(row).toEqual({
        uuid: "e1",
        position: 3,
        date: DateTime.fromISO("2026-12-23T10:00:00.000Z").toISO(),
        try: 1,
        queue: true,
        type: "write",
        model: "res.partner",
        method: undefined,
        ids: "[7]",
        values: '{"name":"A"}',
        args: undefined,
        kwargs: undefined,
        fields: undefined,
        options: undefined,
    });
    // As read_records returns it: empty columns are NULL
    const back = fromOutboxRow({
        ...row,
        method: null,
        args: null,
        kwargs: null,
        fields: null,
        options: null,
        queue: 1,
    });
    expect(back.args).toEqual([
        { queue: true, type: "write", model: "res.partner", ids: [7], values: { name: "A" } },
    ]);
    expect(back.date.toISO()).toBe(row.date);
    expect([back.uuid, back.try]).toEqual(["e1", 1]);
});

test("a call of a method keeps its arguments", () => {
    const call = {
        type: "call",
        model: "pos.order",
        method: "action_x",
        args: [[1], { a: false }],
        kwargs: { context: {} },
    };
    const back = fromOutboxRow({ ...toOutboxRow(entry("e1", call), 1), ids: null, values: null });
    expect(back.args[0]).toEqual({ ...call, queue: true });
});

test("the outbox is read in the order of the queue", async () => {
    const storage = fakeStorage({
        read_records: () => ({
            outbox: [
                { ...toOutboxRow(entry("b"), 2), queue: 1 },
                { ...toOutboxRow(entry("a"), 1), queue: 1 },
            ],
        }),
    });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    const entries = await outbox.load();
    expect(entries.map((e) => e.uuid)).toEqual(["a", "b"]);
    // Already written: nothing to write again, a new entry comes after them
    await outbox.sync([...entries, entry("c")]);
    expect(writes(storage)).toEqual([
        ["write_records", { writes: { outbox: [toOutboxRow(entry("c"), 3)] }, deletes: {} }],
    ]);
});

test("the outbox follows the queue: added, retried, replayed", async () => {
    const storage = fakeStorage({ read_records: () => ({}) });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    await outbox.load();
    const queue = [entry("a"), entry("b")];
    await outbox.sync(queue);
    // Nothing changed: nothing sent
    await outbox.sync(queue);
    // The first replay failed (one more try), then succeeded
    queue[0] = entry("a", {}, 2);
    await outbox.sync(queue);
    queue.shift();
    await outbox.sync(queue);
    expect(writes(storage).map(([, request]) => request)).toEqual([
        {
            writes: { outbox: [toOutboxRow(entry("a"), 1), toOutboxRow(entry("b"), 2)] },
            deletes: {},
        },
        { writes: { outbox: [toOutboxRow(entry("a", {}, 2), 1)] }, deletes: {} },
        { writes: {}, deletes: { outbox: ["a"] } },
    ]);
});

test("nothing is synced before the outbox is read and restored", async () => {
    let release;
    const storage = fakeStorage({
        read_records: () => new Promise((resolve) => (release = resolve)),
    });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    // network.unsyncData: a call queued since the start, before the outbox is read
    const queue = [entry("new")];
    outbox.load((entries) => queue.unshift(...entries));
    const sync = outbox.sync(queue);
    await Promise.resolve();
    await Promise.resolve();
    expect(writes(storage)).toEqual([]);
    release({ outbox: [{ ...toOutboxRow(entry("old"), 1), queue: 1 }] });
    await sync;
    // The entry kept before the reload is back in the queue, ahead: not deleted
    expect(queue.map((e) => e.uuid)).toEqual(["old", "new"]);
    expect(writes(storage).map(([, request]) => request)).toEqual([
        { writes: { outbox: [toOutboxRow(entry("new"), 2)] }, deletes: {} },
    ]);
});

test("without the storage at start, nothing kept is read nor deleted", async () => {
    const storage = fakeStorage({ read_records: () => ({ outbox: [] }) });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    // The PoS stopped waiting for the storage when it started
    expect(await outbox.load(undefined, Promise.resolve(null))).toEqual([]);
    await outbox.sync([entry("a")]);
    expect(storage.requests.map(([type, request]) => [type, request.deletes])).toEqual([
        ["write_records", {}],
    ]);
});

test("a call that cannot be written as JSON stays in memory only", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const storage = fakeStorage({ read_records: () => ({}) });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    await outbox.load();
    const loop = {};
    loop.self = loop;
    await outbox.sync([entry("bad", { values: loop }), entry("good")]);
    expect.verifySteps([
        "[PoS storage: new] A call of the offline queue could not be kept locally:",
    ]);
    expect(writes(storage)[0][1].writes.outbox.map((row) => row.uuid)).toEqual(["good"]);
});

test("a failed write is logged, never thrown, and tried again", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    let calls = 0;
    const storage = fakeStorage({
        read_records: () => ({}),
        write_records: () => {
            if (!calls++) {
                throw new Error("disk full");
            }
            return {};
        },
    });
    const outbox = new Outbox({ storage: Promise.resolve(storage) });
    await outbox.load();
    await outbox.sync([entry("a")]);
    expect.verifySteps(["[PoS storage: new] The offline queue could not be kept locally:"]);
    await outbox.sync([entry("a")]);
    expect(writes(storage).length).toBe(2);
});

test("without storage, nothing is read nor written", async () => {
    const outbox = new Outbox({ storage: Promise.resolve(null) });
    expect(await outbox.load()).toEqual([]);
    await outbox.sync([entry("a")]);
});

/** An error of the server, as rpc makes it */
function serverError(exceptionName) {
    return Object.assign(new RPCError("Odoo Server Error"), { exceptionName });
}

test("a call that cannot succeed is dropped, the others wait or are tried again", () => {
    expect(afterFailedReplay(new ConnectionLostError(), 9)).toBe("keep");
    expect(afterFailedReplay(serverError("odoo.http.session.SessionExpiredException"), 9)).toBe(
        "keep"
    );
    expect(afterFailedReplay(serverError("odoo.exceptions.ValidationError"), 1)).toBe("drop");
    // Maybe for a moment, e.g. a lock of the database
    expect(afterFailedReplay(serverError("psycopg2.OperationalError"), 1)).toBe("retry");
    expect(afterFailedReplay(serverError("psycopg2.OperationalError"), MAX_TRIES)).toBe("drop");
    expect(afterFailedReplay(new TypeError("answer not processed"), 1)).toBe("drop");
});
