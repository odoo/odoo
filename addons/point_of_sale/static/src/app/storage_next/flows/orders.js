/**
 * Flow of the orders: the records created by the register (orders, their lines and
 * payments...) are kept in the local database until the server has them.
 *
 * - their tables, built from the fields the server announces (prepareOrderTables);
 * - their writes (OrderStorage): only what changed, sent in one transaction, without reading
 *   anything back;
 * - their reload when the PoS starts (readOrderData): read once, converted back to the raw
 *   values of the records.
 */
import { EXTRA_COLUMN } from "@point_of_sale/app/storage_next/protocol/columns";
import { SERIALIZED_UI_STATE_PROP } from "@point_of_sale/app/models/related_models/utils";

/**
 * The models of the records created by the register, and their key: an uuid is given when
 * the record is created, before the server gives it an id (the PoS adds it to
 * product.attribute.custom.value too).
 */
export const ORDER_MODELS = [
    { name: "pos.order", key: "uuid" },
    { name: "pos.order.line", key: "uuid" },
    { name: "pos.payment", key: "uuid" },
    { name: "product.attribute.custom.value", key: "uuid" },
    { name: "pos.prep.order", key: "uuid" },
    { name: "pos.prep.line", key: "uuid" },
];

/**
 * Column of the state of the interface of a record (record.uiState: selected line, screen,
 * what was already sent to the kitchen...), which the server never gets. Two underscores:
 * never the name of an Odoo field.
 */
export const UI_STATE_COLUMN = "__ui_state";

/**
 * The tables of the order models, as sync_models expects them.
 *
 * @param {Object<string, Object<string, { type: string }>>} relations the fields of each
 *     model, as announced by the server (PosDataPlugin.relations)
 * @returns {{ name: string, key: "id"|"uuid", fields: Object<string, { type: string }> }[]}
 *     the models the server sent, others (module not installed) are left out
 */
export function getOrderModels(relations) {
    return ORDER_MODELS.filter(({ name }) => relations[name]).map(({ name, key }) => ({
        name,
        key,
        fields: {
            // Only the type is needed to build a column
            ...Object.fromEntries(
                Object.entries(relations[name]).map(([field, { type }]) => [field, { type }])
            ),
            [UI_STATE_COLUMN]: { type: "text" },
        },
    }));
}

/**
 * Creates the tables of the order models, or adds the columns of their new fields.
 *
 * @param {import("../client/storage_client").StorageClient} storage
 * @param {Object} relations see getOrderModels
 * @returns {Promise<{ table: string, created: boolean, added: string[] }[]>}
 */
export function prepareOrderTables(storage, relations) {
    return storage.request("sync_models", { models: getOrderModels(relations) });
}

/** Field types kept as JSON: the ids of a x2many, a json field... */
const JSON_TYPES = new Set(["many2many", "one2many", "json", "properties"]);
const X2MANY_TYPES = new Set(["many2many", "one2many"]);

/**
 * The fields of a model whose values are kept as JSON, so a text must be encoded too.
 *
 * @param {Object<string, { type: string }>} [fields] of the model (PosDataPlugin.relations)
 * @returns {string[]}
 */
export function getJsonFields(fields) {
    return Object.entries(fields || {})
        .filter(([, { type }]) => JSON_TYPES.has(type))
        .map(([field]) => field);
}

/**
 * Records ready to be written: the text a json field holds (e.g. the receipt of a payment
 * terminal) is written as JSON too, or it could not be told from JSON once read back.
 *
 * @param {Object<string, Object[]>} writes records by model; not modified
 * @param {Object} relations the fields of each model (PosDataPlugin.relations)
 * @returns {Object<string, Object[]>}
 */
export function encodeJsonTexts(writes, relations) {
    const encode = (record, fields) => {
        const texts = fields.filter((field) => typeof record[field] === "string");
        const encoded = texts.map((field) => [field, JSON.stringify(record[field])]);
        return texts.length ? { ...record, ...Object.fromEntries(encoded) } : record;
    };
    return Object.fromEntries(
        Object.entries(writes).map(([model, records]) => {
            const fields = getJsonFields(relations?.[model]);
            return [model, records.map((record) => encode(record, fields))];
        })
    );
}

/** A value kept as JSON; as it is when it is not JSON, rather than losing every record */
function parseJson(value) {
    try {
        return JSON.parse(value);
    } catch {
        return value;
    }
}

/**
 * A row of a table, converted back to the raw values of the record (see toSqlValue in
 * worker/records.js): it takes the type of each field, which only the page knows.
 *
 * @param {Object} row as read_records returns it
 * @param {Object<string, { type: string }>} fields of the model, as the server announces them
 * @returns {Object} the raw values of the record; a column without field is left out
 */
export function deserializeRecord(row, fields) {
    const record = {};
    for (const [column, value] of Object.entries(row)) {
        if (column === UI_STATE_COLUMN) {
            if (value) {
                // As the PoS expects it to restore the state (Base.restoreState)
                record[SERIALIZED_UI_STATE_PROP] = value;
            }
            continue;
        }
        if (column === EXTRA_COLUMN) {
            Object.assign(record, value ? parseJson(value) : {});
            continue;
        }
        const type = fields[column]?.type;
        if (!type) {
            // A field gone since it was written: its column stays until the next reset
            continue;
        }
        if (value === null) {
            record[column] = X2MANY_TYPES.has(type) ? [] : false;
        } else if (type === "boolean") {
            record[column] = Boolean(value);
        } else if (JSON_TYPES.has(type)) {
            record[column] = parseJson(value);
        } else {
            record[column] = value;
        }
    }
    return record;
}

/**
 * The records of the orders kept by the local database, as the PoS loads them.
 *
 * @param {import("../client/storage_client").StorageClient} storage
 * @param {Object} relations the fields of each model (PosDataPlugin.relations)
 * @returns {Promise<Object<string, Object[]>>}
 */
export async function readOrderData(storage, relations) {
    const models = ORDER_MODELS.map(({ name }) => name).filter((name) => relations[name]);
    const rows = await storage.request("read_records", { models });
    return Object.fromEntries(
        Object.entries(rows).map(([model, modelRows]) => [
            model,
            modelRows.map((row) => deserializeRecord(row, relations[model])),
        ])
    );
}

/** ms after the last change before writing, so that a burst of scans is one write */
export const WRITE_DELAY = 300;
/** ms before the records of a failed write are tried again */
export const RETRY_DELAY = 10_000;
/** The worker does not run any more: no write can succeed until the page is reloaded */
const STOPPED = new Set(["worker_failed", "closed"]);

/**
 * Whether the local database keeps an order. As the legacy storage does: an order leaves it
 * once it is finalized and synced, or cancelled. (The legacy rule also tests the session of
 * the order, through a field pos.order does not have: that test never applies.)
 */
function keepsOrder(order) {
    if (!order) {
        return true;
    }
    return !((order.finalized && !order.isUnsyncedPaid) || order.state === "cancel");
}

/** Whether the local database keeps a record: the records of an order follow it */
const KEEPS = {
    "pos.order": (order) => keepsOrder(order),
    "pos.order.line": (line) => keepsOrder(line.order_id),
    "pos.payment": (payment) => keepsOrder(payment.pos_order_id),
    "product.attribute.custom.value": (value) => keepsOrder(value.pos_order_line_id?.order_id),
    "pos.prep.order": (prepOrder) => Boolean(prepOrder.pos_order_id),
    "pos.prep.line": (prepLine) => Boolean(prepLine.prep_order_id),
};

/**
 * A copy of a value of a record that can cross postMessage (records hold proxies, Sets).
 *
 * @param {any} value
 * @returns {any}
 */
export function plain(value) {
    if (value instanceof Set) {
        return Array.from(value);
    }
    if (value && typeof value === "object") {
        return JSON.parse(JSON.stringify(Array.isArray(value) ? Array.from(value) : value));
    }
    return value;
}

/**
 * A record as its table keeps it: its raw values (a many2one is an id, a x2many the list of
 * its ids) and the state of its interface.
 *
 * @param {Object} record a record of the models of the PoS
 * @returns {Object} the values by column
 */
export function serializeRecord(record) {
    const serialized = {};
    for (const [field, value] of Object.entries(record.raw)) {
        serialized[field] = plain(value);
    }
    const state = record.serializeState();
    serialized[UI_STATE_COLUMN] = state ? JSON.stringify(state) : null;
    return serialized;
}

/**
 * Keeps the records of the orders in the local database: the changes of the models are
 * noted, and written WRITE_DELAY ms after the last one, one write at a time.
 */
export class OrderStorage {
    /**
     * @param {Object} params
     * @param {Object} params.models the models of the PoS (PosDataPlugin.models)
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.ready the
     *     storage, once the tables of the orders are prepared; null: nothing is written
     * @param {() => Object} params.getRelations the fields of each model
     *     (PosDataPlugin.relations)
     * @param {() => void} [params.onNotKept] records could not be written, tried again or not
     */
    constructor({ models, ready, getRelations, onNotKept = () => {} }) {
        this.models = models;
        this.ready = ready;
        this.getRelations = getRelations;
        this.onNotKept = onNotKept;
        this._changed = new Map(); // model -> ids (in memory) of the records changed
        this._deleted = new Map(); // model -> uuids of the records deleted
        // model -> uuids of the records written, to delete them. By uuid: the id of a record
        // in memory changes once synced (its uuid, then the id given by the server)
        this._written = new Map();
        this._uuidById = new Map(); // model -> Map(id in memory -> uuid), kept up to date
        this._failed = { changed: new Map(), deleted: new Map() }; // of the failed writes
        this._timer = null;
        this._retryTimer = null;
        this._writing = Promise.resolve();
        this._loading = false;
    }

    /** Follows the changes of the order models */
    start() {
        for (const { name } of ORDER_MODELS) {
            const model = this.models[name];
            if (!model) {
                continue;
            }
            this._written.set(name, new Set());
            this._uuidById.set(name, new Map());
            model.addEventListener("create", ({ ids }) =>
                ids.forEach((id) => this.markChanged(name, id))
            );
            model.addEventListener("update", ({ id }) => this.markChanged(name, id));
            model.addEventListener("delete", ({ id, key }) => this.markDeleted(name, id, key));
        }
        // Closing the page: what is noted is sent, without waiting (the worker may stop first)
        window.addEventListener("pagehide", () => {
            this.flush();
            this._retry();
        });
    }

    /**
     * Reloads the records kept by the local database: they are not written again, but their
     * uuid is known, to delete them later (e.g. right away, if the server lost an order).
     *
     * @param {Object<string, Object[]>} data the records read, by model (see readOrderData)
     * @param {() => Promise<any>} loadRecords creates them in the models
     * @returns {Promise<any>} what loadRecords returns
     */
    async load(data, loadRecords) {
        for (const [model, records] of Object.entries(data)) {
            for (const record of records) {
                this._written.get(model)?.add(record.uuid);
                this._uuidById.get(model)?.set(record.id, record.uuid);
            }
        }
        this._loading = true;
        try {
            return await loadRecords();
        } finally {
            this._loading = false;
        }
    }

    /**
     * Notes a record to write, unless the records are being reloaded.
     *
     * @param {string} model
     * @param {number|string} id the id of the record in memory
     */
    markChanged(model, id) {
        if (this._loading) {
            return;
        }
        // Its uuid now: once deleted from memory, the record cannot tell it any more
        const uuid = this.models[model].get(id)?.uuid;
        if (uuid) {
            this._uuidById.get(model)?.set(id, uuid);
            this._deleted.get(model)?.delete(uuid);
            this._failed.deleted.get(model)?.delete(uuid);
        }
        this._note(this._changed, model, id);
        this._schedule();
    }

    /**
     * Notes a record to delete.
     *
     * @param {string} model
     * @param {number|string} id the id of the record in memory
     * @param {number|string} [key] its key, as the delete event gives it: its uuid for most
     *     of the order models
     */
    markDeleted(model, id, key) {
        this._changed.get(model)?.delete(id);
        const uuid = this._uuidById.get(model)?.get(id) ?? key;
        if (uuid !== undefined) {
            this._note(this._deleted, model, uuid);
        }
        this._schedule();
    }

    /**
     * Writes what is noted now. One write at a time: what changes meanwhile goes to the next.
     *
     * @returns {Promise<Object<string, Object[]>>} the records written, by model
     */
    flush() {
        clearTimeout(this._timer);
        this._timer = null;
        const { _changed: changed, _deleted: deleted } = this;
        this._changed = new Map();
        this._deleted = new Map();
        return this._send(changed, deleted);
    }

    /** Sends these notes in one write; if it fails, their records are tried again later */
    _send(changed, deleted, retried = false) {
        const changes = this._takeChanges(changed, deleted);
        // Never rejects (nobody waits for the delayed writes): a failed write is reported,
        // and does not stop the next ones
        this._writing = this._writing.then(() =>
            this._write(changes).catch((error) => {
                console.warn(
                    "[PoS storage: new] The changes of the orders could not be written:",
                    error
                );
                this._keepFailed(changed, changes.deletes);
                if (!STOPPED.has(error.code)) {
                    this._retryTimer ??= setTimeout(() => this._retry(), RETRY_DELAY);
                }
                if (retried || error.code === "worker_failed") {
                    this.onNotKept();
                }
                return {};
            })
        );
        return this._writing;
    }

    /** Notes what a failed write held, but what was written again since */
    _keepFailed(changed, deletes) {
        for (const [model, ids] of changed) {
            ids.forEach((id) => this._note(this._failed.changed, model, id));
        }
        for (const [model, uuids] of Object.entries(deletes)) {
            const written = this._written.get(model);
            for (const uuid of uuids.filter((uuid) => !written.has(uuid))) {
                written.add(uuid);
                this._note(this._failed.deleted, model, uuid);
            }
        }
    }

    /** Tries the failed writes again, one record at a time: one refused holds no other back */
    _retry() {
        clearTimeout(this._retryTimer);
        this._retryTimer = null;
        const { changed, deleted } = this._failed;
        this._failed = { changed: new Map(), deleted: new Map() };
        for (const [model, ids] of changed) {
            ids.forEach((id) => this._send(new Map([[model, new Set([id])]]), new Map(), true));
        }
        for (const [model, uuids] of deleted) {
            uuids.forEach((uuid) =>
                this._send(new Map(), new Map([[model, new Set([uuid])]]), true)
            );
        }
    }

    /**
     * Writes every record of the orders now (the PoS asks for it at key moments, e.g. once
     * an order is paid): also the ones whose state of interface changed without any event.
     *
     * @returns {Promise<Object<string, Object[]>>} the records written, by model
     */
    flushAll() {
        for (const name of this._written.keys()) {
            for (const record of this.models[name].getAll()) {
                this.markChanged(name, record.id);
            }
        }
        return this.flush();
    }

    /** Adds an id or a uuid to the notes of a model */
    _note(map, model, id) {
        if (!map.has(model)) {
            map.set(model, new Set());
        }
        map.get(model).add(id);
    }

    /** Writes WRITE_DELAY ms after the last change */
    _schedule() {
        clearTimeout(this._timer);
        this._timer = setTimeout(() => this.flush(), WRITE_DELAY);
    }

    /** What to send for these notes: written if still kept, deleted otherwise */
    _takeChanges(changed, deleted) {
        const writes = {};
        const deletes = {};
        // Only a record written before: nothing to delete otherwise
        const addDelete = (model, uuid) => {
            if (this._written.get(model)?.delete(uuid)) {
                (deletes[model] ||= []).push(uuid);
            }
        };
        for (const [model, ids] of changed) {
            for (const id of ids) {
                const record = this.models[model].get(id);
                if (record && KEEPS[model](record)) {
                    (writes[model] ||= []).push(serializeRecord(record));
                    this._written.get(model).add(record.uuid);
                } else if (record) {
                    // e.g. an order synced: its id is now the one of the server
                    addDelete(model, record.uuid);
                }
            }
        }
        for (const [model, uuids] of deleted) {
            uuids.forEach((uuid) => addDelete(model, uuid));
        }
        return { writes, deletes };
    }

    /** Sends one write to the worker, if there is anything to write */
    async _write({ writes, deletes }) {
        if (!Object.keys(writes).length && !Object.keys(deletes).length) {
            return {};
        }
        const storage = await this.ready;
        if (storage) {
            await storage.request("write_records", {
                writes: encodeJsonTexts(writes, this.getRelations()),
                deletes,
            });
        }
        return writes;
    }
}
