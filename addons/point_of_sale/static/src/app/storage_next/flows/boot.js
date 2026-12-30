/**
 * Flow of the server data: the records of load_data (products, partners, taxes...) are kept
 * in the local database, as the legacy storage kept them in IndexedDB. The PoS then starts
 * offline, asks the server only for what changed since, and loads on demand only what it
 * lacks.
 *
 * The boot mechanism of the PoS stays as it is (merge of the cache and of the server data,
 * records removed on the server, unique models...): only its accesses to the storage come
 * here (see switch.js). During the session, the records changed or deleted in memory (bus,
 * answers of the server) are noted, and written by batches (see follow).
 */
import { EXTRA_COLUMN } from "@point_of_sale/app/storage_next/protocol/columns";
import { uuidv4 } from "@point_of_sale/utils";
import {
    deserializeRecord,
    encodeJsonTexts,
    ORDER_MODELS,
    plain,
    WRITE_DELAY,
} from "@point_of_sale/app/storage_next/flows/orders";

const ORDER_MODEL_NAMES = new Set(ORDER_MODELS.map(({ name }) => name));

/**
 * Whether a model holds server data: the records created by the register go through
 * flows/orders.js, not through the cache.
 *
 * @param {string} model
 * @returns {boolean}
 */
export function isServerModel(model) {
    return !ORDER_MODEL_NAMES.has(model);
}

/** A server record as its table keeps it: its raw values (a many2one is an id...) */
function serializeServerRecord(record) {
    return Object.fromEntries(
        Object.entries(record.raw).map(([field, value]) => [field, plain(value)])
    );
}

/** Whether two values are the same once in a table, which keeps false and nothing as NULL */
function isSameValue(a, b) {
    return (a ?? false) === (b ?? false) || JSON.stringify(a) === JSON.stringify(b);
}

/**
 * A record that can cross postMessage. The data plugin also passes the raw values of a record
 * in memory (record.raw, e.g. after a write): a read-only proxy, which cannot be copied. It
 * gives its values as JSON, its Sets as lists. The records of load_data are plain already.
 */
function toPlainRecord(record) {
    return record?.__deepImmutable ? JSON.parse(JSON.stringify(record)) : record;
}

/**
 * The columns every server record has, even when its model does not list them among its
 * fields: its key, and write_date, which the server adds to every record it sends
 * (_load_pos_data_read). Without write_date, the PoS would tell the server it has a record
 * as of now, and the server would no longer send its changes. EXTRA_COLUMN holds the other
 * values the server adds.
 */
const SERVER_COLUMNS = {
    id: { type: "integer" },
    write_date: { type: "datetime" },
    [EXTRA_COLUMN]: { type: "text" },
};

/** The tables of server models, as sync_models expects them: one column per field */
function describeModels(names, relations) {
    return names.map((name) => ({
        name,
        key: "id",
        fields: {
            ...SERVER_COLUMNS,
            ...Object.fromEntries(
                Object.entries(relations[name]).map(([field, { type }]) => [field, { type }])
            ),
        },
    }));
}

/** The server data kept in the local database */
export class ServerCache {
    /**
     * @param {Object} params
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.storage
     *     null: nothing is kept
     * @param {() => Object} params.getRelations the fields of each model, once the data is
     *     loaded (PosDataPlugin.relations)
     * @param {number} [params.delay=WRITE_DELAY] ms between the last change of a record and
     *     its write
     */
    constructor({ storage, getRelations, delay = WRITE_DELAY }) {
        this.storage = storage;
        this.getRelations = getRelations;
        this.delay = delay;
        // Whether the data the PoS started with is written: long with a big catalog
        this.booted = false;
        // Whether the PoS started from records kept here: only what changed is left to write
        this.warm = false;
        // Whether a write failed: the cache may lack records the PoS has in memory
        this.incomplete = false;
        this._tables = new Set(); // models whose table is up to date with their fields
        this._writing = Promise.resolve();
        this._models = null;
        this._changed = new Map(); // model -> ids of the records changed in memory
        this._deleted = new Map(); // model -> ids of the records deleted from memory
        // model -> id -> the values just written, until the next flush (see _isJustWritten)
        this._written = new Map();
        this._timer = null;
    }

    /**
     * Follows the changes of the server records in memory, as the legacy listeners did:
     * a record updated is written again, a record deleted is deleted, WRITE_DELAY ms after
     * the last change.
     *
     * @param {Object} models the models of the PoS (PosDataPlugin.models), once loaded
     * @param {() => boolean} [isLoading] true while records of the cache are loaded in memory:
     *     what they change comes from it, and is not written again
     */
    follow(models, isLoading = () => false) {
        this._models = models;
        for (const name of Object.keys(this.getRelations() || {})) {
            if (!isServerModel(name) || !models[name]) {
                continue;
            }
            const follow = (event, notes, otherNotes) =>
                models[name].addEventListener(event, ({ id }) => {
                    if (!isLoading()) {
                        this._mark(notes(), otherNotes(), name, id);
                    }
                });
            // The notes are read at each event: a flush replaces them
            follow(
                "update",
                () => this._changed,
                () => this._deleted
            );
            follow(
                "delete",
                () => this._deleted,
                () => this._changed
            );
        }
        this._writing.then(() => (this.booted = true));
        // Closing the page: what is noted is sent, without waiting
        window.addEventListener("pagehide", () => this.flush());
    }

    /**
     * Writes now what is noted.
     *
     * @returns {Promise<void>} never rejects, a failure is logged
     */
    flush() {
        clearTimeout(this._timer);
        this._timer = null;
        const writes = {};
        const deletes = {};
        for (const [model, ids] of this._changed) {
            const records = [...ids]
                .map((id) => this._models[model].get(id))
                .filter(Boolean)
                .map(serializeServerRecord)
                .filter((record) => !this._isJustWritten(model, record));
            if (records.length) {
                writes[model] = records;
            }
        }
        for (const [model, ids] of this._deleted) {
            deletes[model] = [...ids];
        }
        this._changed = new Map();
        this._deleted = new Map();
        this._written = new Map();
        return this._send({ writes, deletes });
    }

    /**
     * Whether a record changed in memory only holds what was just written: the server data is
     * written when it is received, and also changes the records in memory. Any other value, or
     * a value that was not received, and the record is written again.
     */
    _isJustWritten(model, record) {
        const written = this._written.get(model)?.get(record.id);
        return (
            Boolean(written) &&
            Object.entries(record).every(([field, value]) => isSameValue(value, written[field]))
        );
    }

    /** Remembers what is written, for the records in memory, until the next flush */
    _noteWritten(writes) {
        for (const [model, records] of writes) {
            const inMemory = records.filter(({ id }) => this._models?.[model]?.get(id));
            if (!inMemory.length) {
                continue;
            }
            if (!this._written.has(model)) {
                this._written.set(model, new Map());
            }
            inMemory.forEach((record) => this._written.get(model).set(record.id, record));
            this._timer ??= setTimeout(() => this.flush(), this.delay);
        }
    }

    /**
     * The records kept, read once when the PoS starts, as the boot mechanism expects them.
     *
     * @param {Object} params the models and their fields, as saved by the PoS
     *     (pos_data_params): the data is not loaded yet
     * @param {Promise<?Object>} [storage] the storage to read from, e.g. one the PoS waits
     *     for a limited time when it starts
     * @returns {Promise<Object<string, Object[]>>}
     */
    async read(params, storage = this.storage) {
        storage = await storage;
        const models = Object.keys(params || {}).filter(isServerModel);
        if (!storage || !models.length) {
            return {};
        }
        const rows = await storage.request("read_records", { models });
        this.warm = Object.values(rows).some((records) => records.length);
        return Object.fromEntries(
            Object.entries(rows).map(([model, records]) => {
                // The key always comes back, as it is (a number or a text), even for a model
                // that does not list "id" among its fields: without it, the record would get a
                // new id in memory and no longer match the server. So does write_date (see
                // SERVER_COLUMNS)
                const fields = { ...params[model].relations, ...SERVER_COLUMNS };
                return [model, records.map((row) => deserializeRecord(row, fields))];
            })
        );
    }

    /**
     * Rows of the table of a model, as records the PoS loads, once the data is loaded (e.g.
     * the customers found by the worker, see flows/search.js).
     *
     * @param {string} model
     * @param {Object[]} rows as the worker reads them from the table of the model
     * @param {Object} [relations] the fields of each model, before the data is loaded
     * @returns {Object[]} the records, their values converted back (see read)
     */
    toRecords(model, rows, relations = this.getRelations()) {
        const fields = { ...relations?.[model], ...SERVER_COLUMNS };
        return rows.map((row) => deserializeRecord(row, fields));
    }

    /**
     * Whether the cache can be read instead of asking the server: not when a write failed, nor
     * while a whole catalog is written at the first start, which is long.
     */
    get isReliable() {
        return !this.incomplete && (this.booted || this.warm);
    }

    /**
     * Some of the records kept (see flows/records.js).
     *
     * @param {Array<{ model: string, field: string, values: number[] }>} requests the records
     *     of a model whose field has one of these values
     * @param {Promise<?Object>} [storage] see read
     * @param {Object} [relations] see toRecords
     * @returns {Promise<Object[][]>} the records of each request
     */
    async find(requests, storage = this.storage, relations = undefined) {
        storage = await storage;
        if (!storage) {
            return requests.map(() => []);
        }
        // What is noted or being written first: a record changed meanwhile must be up to date,
        // a record deleted must not come back
        await this.flush();
        const answers = await storage.request("find_records", { requests });
        return answers.map((rows, index) => this.toRecords(requests[index].model, rows, relations));
    }

    /**
     * Records received from the server, written in the background, one write at a time.
     *
     * @param {Object<string, Object[]>} serverData records by model; those of the orders and
     *     of a model without fields are left out
     * @returns {Promise<void>} resolved once written; never rejects, a failure is logged
     */
    write(serverData) {
        return this._send({ writes: serverData, isReceived: true });
    }

    /**
     * Records removed on the server, deleted in the background.
     *
     * @param {string} model
     * @param {number[]} ids
     * @returns {Promise<void>} never rejects, a failure is logged
     */
    delete(model, ids) {
        return this._send({ deletes: { [model]: ids } });
    }

    /**
     * Creates the tables of these models if they are missing, before records are written to them
     * without the page (see download.js).
     *
     * @param {string[]} models those without fields are left out
     * @returns {Promise<void>} never rejects, a failure is logged
     */
    prepareTables(models) {
        return this._queue((storage) => this._prepareTables(storage, models));
    }

    /** Notes a record (as changed or deleted, the last event wins) and delays the write */
    _mark(notes, otherNotes, model, id) {
        otherNotes.get(model)?.delete(id);
        if (!notes.has(model)) {
            notes.set(model, new Set());
        }
        notes.get(model).add(id);
        clearTimeout(this._timer);
        this._timer = setTimeout(() => this.flush(), this.delay);
    }

    /**
     * Writes and deletes the records of server models, in the background, one write at a
     * time. The records of the orders, and those of a model the PoS has no fields for (no
     * table), are left out.
     */
    _send({ writes = {}, deletes = {}, isReceived = false }) {
        const keep = (changes) =>
            Object.entries(changes).filter(
                ([model, records]) => isServerModel(model) && records?.length
            );
        const pendingWrites = keep(writes).map(([model, records]) => {
            // The receipt templates (ir.ui.view) come without an id. The models of the PoS give
            // one to such a record, on the values themselves: here first, or it depends on
            // which comes first, the write or the loading in memory
            records.filter((record) => !record.id).forEach((record) => (record.id = uuidv4()));
            return [model, records.map(toPlainRecord)];
        });
        const pendingDeletes = keep(deletes);
        if (isReceived) {
            this._noteWritten(pendingWrites);
        }
        if (!pendingWrites.length && !pendingDeletes.length) {
            return this._writing;
        }
        return this._queue(async (storage) => {
            const models = [...pendingWrites, ...pendingDeletes].map(([model]) => model);
            await this._prepareTables(storage, [...new Set(models)]);
            const withTable = (changes) =>
                Object.fromEntries(changes.filter(([model]) => this._tables.has(model)));
            const request = {
                writes: encodeJsonTexts(withTable(pendingWrites), this.getRelations()),
                deletes: withTable(pendingDeletes),
            };
            if (Object.keys(request.writes).length || Object.keys(request.deletes).length) {
                await storage.request("write_records", request);
            }
        });
    }

    /** Creates the tables of these models, or adds the columns of their new fields */
    async _prepareTables(storage, models) {
        const relations = this.getRelations() || {};
        const missing = models.filter((model) => !this._tables.has(model) && relations[model]);
        if (missing.length) {
            await storage.request("sync_models", { models: describeModels(missing, relations) });
            missing.forEach((model) => this._tables.add(model));
        }
    }

    /** Never rejects (nobody waits for these writes): a failed write is reported */
    _queue(task) {
        this._writing = this._writing.then(async () => {
            const storage = await this.storage;
            if (!storage) {
                return;
            }
            try {
                await task(storage);
            } catch (error) {
                this.incomplete = true;
                console.warn(
                    "[PoS storage: new] The server data could not be kept locally:",
                    error
                );
            }
        });
        return this._writing;
    }
}
