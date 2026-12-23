/**
 * Flow of the offline queue: the calls to the server made offline (network.unsyncData:
 * create, write, delete, callRelated...) are kept in the outbox table of the local database,
 * so that a reload of the page does not lose them.
 *
 * The queue in memory stays the truth during the session: the data plugin fills it and
 * replays it as before (execute, syncData). After each of them, the outbox is brought in
 * line with it, at once: new entries are written, replayed ones deleted, failed ones keep
 * their number of tries. When the PoS starts, the outbox is read back into the queue, before
 * the first replay.
 */
import { ConnectionAbortedError, ConnectionLostError, RPCError } from "@web/core/network/rpc";

const { DateTime } = luxon;

const OUTBOX = "outbox";

/** The parameters of the call (the first argument of execute) kept in their own column */
const CALL_KEYS = [
    "type",
    "model",
    "method",
    "ids",
    "values",
    "args",
    "kwargs",
    "fields",
    "options",
];
/** Those kept as JSON */
const JSON_KEYS = new Set(["ids", "values", "args", "kwargs", "fields", "options"]);

/**
 * An entry of the queue as a row of the outbox: one column per parameter of the call, JSON
 * for the values that are not a plain string.
 *
 * @param {{ args: Object[], date: DateTime, try: number, uuid: string }} entry an entry of
 *     network.unsyncData
 * @param {number} position its place in the queue, to replay the calls in order
 * @returns {Object} the row; throws when a value cannot be written as JSON (e.g. a record
 *     of the PoS, which refers to itself)
 */
export function toOutboxRow(entry, position) {
    const call = entry.args[0] || {};
    const row = {
        uuid: entry.uuid,
        position,
        date: entry.date?.toISO?.() || null,
        try: entry.try,
        queue: call.queue,
    };
    for (const key of CALL_KEYS) {
        const value = call[key];
        row[key] = value !== undefined && JSON_KEYS.has(key) ? JSON.stringify(value) : value;
    }
    return row;
}

/**
 * A row of the outbox as an entry of the queue, as execute queued it.
 *
 * @param {Object} row as read_records returns it
 * @returns {{ args: Object[], date: ?DateTime, try: number, uuid: string }}
 */
export function fromOutboxRow(row) {
    const call = { queue: Boolean(row.queue) };
    for (const key of CALL_KEYS) {
        const value = row[key];
        // An empty column: the call had no such parameter, execute uses its default
        if (value !== null && value !== undefined) {
            call[key] = JSON_KEYS.has(key) ? JSON.parse(value) : value;
        }
    }
    return {
        args: [call],
        date: row.date ? DateTime.fromISO(row.date) : null,
        try: row.try || 1,
        uuid: row.uuid,
    };
}

/** How many times a call is replayed when the server fails without refusing it */
export const MAX_TRIES = 3;

/**
 * What to do with a call of the queue whose replay failed. A call that cannot succeed must not
 * hold the next ones back.
 *
 * @param {Error} error what the replay failed with
 * @param {number} tries how many times the call was tried, this one included
 * @returns {"keep"|"retry"|"drop"} "keep": the server was not reached, or the session expired;
 *     "retry": it failed, maybe for a moment; "drop": it refused the call (an Odoo exception),
 *     failed MAX_TRIES times, or answered what the PoS could not process
 */
export function afterFailedReplay(error, tries) {
    if (error instanceof ConnectionLostError || error instanceof ConnectionAbortedError) {
        return "keep";
    }
    if (!(error instanceof RPCError)) {
        return "drop";
    }
    const name = error.exceptionName || "";
    // As the web client: both show the "session expired" dialog
    if (name.endsWith("SessionExpiredException") || name.endsWith("exceptions.Forbidden")) {
        return "keep";
    }
    return name.startsWith("odoo.exceptions.") || tries >= MAX_TRIES ? "drop" : "retry";
}

/** Keeps network.unsyncData in the outbox table */
export class Outbox {
    /**
     * @param {Object} params
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.storage
     *     null: nothing is kept
     */
    constructor({ storage }) {
        this.storage = storage;
        this._kept = new Map(); // uuid -> { position, try } of the rows written
        this._position = 0;
        this._loaded = Promise.resolve();
        this._writing = Promise.resolve();
    }

    /**
     * Reads the outbox once, when the PoS starts. Until it is read and restored, sync waits:
     * the queue would not hold the entries kept before the reload yet, and they would be
     * deleted.
     *
     * @param {(entries: Object[]) => void} [restore] puts the entries read back into the
     *     queue, before any sync
     * @param {Promise<?Object>} [storage] the storage to read from, e.g. one the PoS waits
     *     for a limited time when it starts; none: nothing is read, nothing kept is deleted
     * @returns {Promise<Object[]>} the entries of the queue, in order; none if it cannot be
     *     read
     */
    load(restore = () => {}, storage = this.storage) {
        const load = (async () => {
            const client = await storage;
            if (!client) {
                return [];
            }
            try {
                const { [OUTBOX]: rows = [] } = await client.request("read_records", {
                    models: [OUTBOX],
                });
                rows.sort((a, b) => a.position - b.position);
                for (const row of rows) {
                    this._kept.set(row.uuid, { position: row.position, try: row.try });
                    this._position = Math.max(this._position, row.position);
                }
                return rows.map(fromOutboxRow);
            } catch (error) {
                console.warn("[PoS storage: new] The offline queue could not be read:", error);
                return [];
            }
        })();
        this._loaded = load.then(restore);
        return load;
    }

    /**
     * Brings the outbox in line with the queue: what was added is written, what is gone is
     * deleted, a new number of tries is written. In the background, one write at a time.
     *
     * @param {Object[]} entries network.unsyncData
     * @returns {Promise<void>} once written; never rejects, a failure is logged
     */
    sync(entries) {
        // The queue as it is when the write runs (with the entries restored by load), copied:
        // it changes while the write runs
        this._writing = Promise.all([this._writing, this._loaded]).then(() =>
            this._write([...entries])
        );
        return this._writing;
    }

    /**
     * Waits for the writes in progress.
     *
     * @returns {Promise<void>} never rejects
     */
    flush() {
        return this._writing;
    }

    /** Sends what differs between the queue and the rows written; never rejects */
    async _write(queue) {
        const storage = await this.storage;
        if (!storage) {
            return;
        }
        const writes = [];
        const written = new Map();
        for (const entry of queue) {
            const kept = this._kept.get(entry.uuid);
            if (kept && kept.try === entry.try) {
                continue;
            }
            const position = kept?.position ?? ++this._position;
            try {
                writes.push(toOutboxRow(entry, position));
                written.set(entry.uuid, { position, try: entry.try });
            } catch (error) {
                // Still replayed in this session, from memory, but lost by a reload
                console.warn(
                    "[PoS storage: new] A call of the offline queue could not be kept locally:",
                    error
                );
            }
        }
        const uuids = new Set(queue.map((entry) => entry.uuid));
        const deletes = [...this._kept.keys()].filter((uuid) => !uuids.has(uuid));
        if (!writes.length && !deletes.length) {
            return;
        }
        try {
            await storage.request("write_records", {
                writes: writes.length ? { [OUTBOX]: writes } : {},
                deletes: deletes.length ? { [OUTBOX]: deletes } : {},
            });
            deletes.forEach((uuid) => this._kept.delete(uuid));
            written.forEach((value, uuid) => this._kept.set(uuid, value));
        } catch (error) {
            console.warn("[PoS storage: new] The offline queue could not be kept locally:", error);
        }
    }
}
