// @odoo-module ignore
/**
 * Keeps the whole catalog in the local database: the products, and what comes with them. The
 * worker asks the server for its inventory (the id and write_date of every record the register
 * should have, see load_catalog_inventory of pos.session) and compares it with its tables:
 * - what it lacks, or has at another date, is downloaded by packets, without the page;
 * - what is not listed any more, and cannot be sold any more, is withdrawn: see withdraw.
 *
 * The same comparison downloads the catalog the first time, resumes after a cut (each packet is
 * a transaction: what is written is not asked again), and finds what changed.
 */
import { CATALOG_MODELS } from "../protocol/catalog.js";
import { StorageError } from "../protocol/errors.js";
import { writeIndexedRecords } from "./search.js";

/** How many records a packet holds, whatever their models */
export const PACKET = 500;

/**
 * What a record belongs to, as [model, field]. When it changes, comes or goes, its product or
 * pricelist is downloaded again, even at the same write_date: its list of variants or of rules
 * may have changed.
 */
const PARENTS = {
    "product.product": ["product.template", "product_tmpl_id"],
    "product.pricelist.item": ["product.pricelist", "pricelist_id"],
};

/** No order points to them: deleted as soon as they are not listed any more */
const DELETED_AT_ONCE = new Set(["product.pricelist.item", "product.uom"]);

/** The records withdrawn and not deleted yet, at SCHEMA_VERSION (see schema.js) */
export const DOWNLOAD_TABLES = [
    `CREATE TABLE withdrawn_records (
        model TEXT,
        id INTEGER,
        PRIMARY KEY (model, id)
    ) WITHOUT ROWID`,
];

/**
 * What may still use a withdrawn record, as [table, column]: the orders kept, and the records
 * of the catalog these orders use. In the order they are deleted: a record before those it uses.
 */
const USED_BY = {
    "product.product": [["pos_order_line", "product_id"]],
    "product.combo.item": [["pos_order_line", "combo_item_id"]],
    "product.combo": [["product_combo_item", "combo_id"]],
    "product.template": [["product_product", "product_tmpl_id"]],
    "product.template.attribute.value": [
        ["pos_order_line", "attribute_value_ids"],
        ["product_product", "product_template_attribute_value_ids"],
        ["product_product", "product_template_variant_value_ids"],
    ],
    "product.template.attribute.line": [["product_template_attribute_value", "attribute_line_id"]],
    "product.attribute": [["product_template_attribute_line", "attribute_id"]],
    "product.pricelist": [
        ["pos_order", "pricelist_id"],
        ["product_pricelist_item", "pricelist_id"],
        ["product_pricelist_item", "base_pricelist_id"],
    ],
    "account.tax": [
        ["pos_order_line", "tax_ids"],
        ["product_template", "taxes_id"],
    ],
};

/** The table of a model of the catalog */
const tableOf = (model) => model.replaceAll(".", "_");

/** The columns of a table; none if it does not exist */
const columnsOf = (db, table) => db.selectValues("SELECT name FROM pragma_table_info(?)", [table]);

/** The catalog the tables keep: by model, the write_date (Unix seconds, or null) of each id */
function readCatalog(db) {
    const kept = new Map();
    for (const model of CATALOG_MODELS) {
        const table = tableOf(model);
        if (columnsOf(db, table).includes("write_date")) {
            const dates = new Map();
            db.exec({
                sql: `SELECT id, CAST(strftime('%s', write_date) AS INTEGER) FROM "${table}"
                      WHERE typeof(id) = 'integer'`,
                rowMode: "array",
                callback: ([id, date]) => {
                    dates.set(id, date);
                },
            });
            kept.set(model, dates);
        }
    }
    return kept;
}

/**
 * Compares what the tables kept before the inventory was asked with it: a record received by
 * the page meanwhile (e.g. a product just created) may not be listed, it must stay.
 *
 * @param {Map<string, Map<number, ?number>>} kept see readCatalog
 * @param {Object<string, [number[], number[]]>} inventory by model, the ids, and their
 *     write_date in the same order
 * @returns {{ missing: Map<string, number[]>, gone: Map<string, number[]> }} by model: to
 *     download, in the order of the inventory, and not listed any more
 */
export function compareInventory(kept, inventory) {
    const missing = new Map();
    const gone = new Map();
    for (const [model, dates] of kept) {
        const [ids, listedDates] = inventory[model] || [[], []];
        const listed = new Set(ids);
        missing.set(
            model,
            ids.filter((id, i) => !dates.has(id) || (dates.get(id) ?? 0) !== listedDates[i])
        );
        gone.set(
            model,
            [...dates.keys()].filter((id) => !listed.has(id))
        );
    }
    return { missing, gone };
}

/**
 * Withdraws the records not listed any more. An order in progress, or not sent yet, may still
 * use them, also in memory: a record stays readable by its id, but a product is not searched,
 * listed nor scanned any more, so it cannot be sold again. It is deleted at a next start, once
 * no order kept uses it (see purgeWithdrawn). Rules and packagings are deleted at once.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Map<string, number[]>} gone see compareInventory
 * @returns {{ withdrawn: Object<string, number[]>, deleted: Object<string, number[]>,
 *     parents: Map<string, Set<number>> }} what was not already withdrawn; `parents`: what
 *     these records belong to (see PARENTS), by model
 */
export function withdraw(db, gone) {
    const withdrawn = {};
    const deleted = {};
    const parents = new Map();
    const noteParents = (model, ids) => {
        const [parent, field] = PARENTS[model] || [];
        if (parent && columnsOf(db, tableOf(model)).includes(field)) {
            const found = db.selectValues(
                `SELECT DISTINCT "${field}" FROM "${tableOf(model)}"
                 WHERE id IN (SELECT value FROM json_each(?))`,
                [JSON.stringify(ids)]
            );
            parents.set(parent, new Set(found));
        }
    };
    db.transaction(() => {
        for (const [model, ids] of gone) {
            if (DELETED_AT_ONCE.has(model)) {
                if (ids.length) {
                    noteParents(model, ids);
                    writeIndexedRecords(db, { deletes: { [model]: ids } });
                    deleted[model] = ids;
                }
                continue;
            }
            const already = new Set(
                db.selectValues("SELECT id FROM withdrawn_records WHERE model = ?", [model])
            );
            const added = ids.filter((id) => !already.has(id));
            if (!added.length) {
                continue;
            }
            withdrawn[model] = added;
            noteParents(model, added);
            const table = tableOf(model);
            const list = JSON.stringify(added);
            db.exec({
                sql: `INSERT INTO withdrawn_records SELECT ?1, value FROM json_each(?2)`,
                bind: [model, list],
            });
            // Without a write_date, it is downloaded again if it is listed again
            const cleared = ["write_date", "barcode", "available_in_pos"].filter((column) =>
                columnsOf(db, table).includes(column)
            );
            db.exec({
                sql: `UPDATE "${table}" SET ${cleared.map((name) => `"${name}" = NULL`).join(", ")}
                      WHERE id IN (SELECT value FROM json_each(?))`,
                bind: [list],
            });
            if (model === "product.template") {
                for (const sql of [
                    "DELETE FROM product_search WHERE rowid IN (SELECT value FROM json_each(?))",
                    `DELETE FROM pos_category_products
                     WHERE product_id IN (SELECT value FROM json_each(?))`,
                    `DELETE FROM pos_product_order
                     WHERE product_id IN (SELECT value FROM json_each(?))`,
                ]) {
                    db.exec({ sql, bind: [list] });
                }
            }
        }
    });
    return { withdrawn, deleted, parents };
}

/**
 * Deletes the withdrawn records that no order kept uses any more. When the database is opened:
 * nothing is in memory yet.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @returns {number} how many were deleted
 */
export function purgeWithdrawn(db) {
    let deleted = 0;
    if (!db.selectValue("SELECT count(*) FROM withdrawn_records")) {
        return deleted;
    }
    db.transaction(() => {
        for (const [model, users] of Object.entries(USED_BY)) {
            const uses = users
                .filter(([table, column]) => columnsOf(db, table).includes(column))
                // A many2one is an id, a many2many a list ("[3,7]"): both are read as JSON
                .map(
                    ([table, column]) =>
                        `SELECT j.value FROM "${table}", json_each("${table}"."${column}") j
                         WHERE j.value IS NOT NULL`
                );
            const unused = db.selectValues(
                `SELECT id FROM withdrawn_records WHERE model = ?
                 ${uses.length ? `AND id NOT IN (${uses.join(" UNION ")})` : ""}`,
                [model]
            );
            if (unused.length) {
                deleted += writeIndexedRecords(db, { deletes: { [model]: unused } }).deleted;
                db.exec({
                    sql: `DELETE FROM withdrawn_records
                          WHERE model = ? AND id IN (SELECT value FROM json_each(?))`,
                    bind: [model, JSON.stringify(unused)],
                });
            }
        }
    });
    return deleted;
}

/**
 * Writes a packet, in one transaction. A record the page received meanwhile, more recent, stays
 * as it is; one that was withdrawn is back.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object<string, Object[]>} records by model, as the server sends them
 * @param {Object<string, string[]>} [jsonFields={}] by model, the fields whose texts are kept
 *     as JSON (see encodeJsonTexts of flows/orders.js)
 * @returns {Object<string, number[]>} the ids written, by model
 */
export function writePacket(db, records, jsonFields = {}) {
    const written = {};
    db.transaction(() => {
        const writes = {};
        for (const [model, values] of Object.entries(records)) {
            const ids = JSON.stringify(values.map(({ id }) => id));
            const dates = new Map(
                db.selectArrays(
                    `SELECT id, write_date FROM "${tableOf(model)}"
                     WHERE id IN (SELECT value FROM json_each(?))`,
                    [ids]
                )
            );
            const recent = values.filter(
                ({ id, write_date }) => !(dates.get(id) && dates.get(id) > (write_date || ""))
            );
            writes[model] = recent.map((record) => {
                const texts = (jsonFields[model] || []).filter(
                    (field) => typeof record[field] === "string"
                );
                return {
                    ...record,
                    ...Object.fromEntries(
                        texts.map((field) => [field, JSON.stringify(record[field])])
                    ),
                };
            });
            written[model] = recent.map(({ id }) => id);
            db.exec({
                sql: `DELETE FROM withdrawn_records
                      WHERE model = ? AND id IN (SELECT value FROM json_each(?))`,
                bind: [model, ids],
            });
        }
        writeIndexedRecords(db, { writes });
    });
    return written;
}

/** Cuts what to download in packets of PACKET records, the models in their order */
function* cutPackets(missing) {
    let packet = {};
    let room = PACKET;
    for (const [model, ids] of missing) {
        for (let start = 0; start < ids.length;) {
            const chunk = ids.slice(start, start + room);
            packet[model] = chunk;
            start += chunk.length;
            room -= chunk.length;
            if (!room) {
                yield packet;
                packet = {};
                room = PACKET;
            }
        }
    }
    if (room < PACKET) {
        yield packet;
    }
}

/**
 * Whether the page may have a record in memory, or need it: one the tables kept before the
 * download, one that points to a product they kept, or a price rule for every product. The rest
 * of a first download is not told: the page reads it when it needs it.
 */
function concernsPage(kept, model, { id, product_tmpl_id, product_id }) {
    const isKept = (parent, parentId) => Boolean(kept.get(parent)?.has(parentId));
    return (
        isKept(model, id) ||
        isKept("product.template", product_tmpl_id) ||
        isKept("product.product", product_id) ||
        (model === "product.pricelist.item" && !product_tmpl_id && !product_id)
    );
}

/** Compares the catalog with the server and downloads what changed, one run at a time */
export class CatalogDownload {
    /**
     * @param {Object} params
     * @param {Object} params.db the open database (an "oo1" DB of SQLite Wasm)
     * @param {(model: string, method: string, args: any[], context: Object) => Promise<any>}
     *     params.callServer see server.js
     * @param {(changes: Object) => void} params.onChange called after a transaction, with the
     *     ids `changed` (see concernsPage), `withdrawn` and `deleted`, by model: the page may
     *     have them in memory
     */
    constructor({ db, callServer, onChange }) {
        this.db = db;
        this.callServer = callServer;
        this.onChange = onChange;
        this._running = null;
    }

    /**
     * Asked again while it runs, it answers with the run in progress. The tables of the models
     * must exist (sync_models): a model without table is left out.
     *
     * @param {Object} params
     * @param {number} params.sessionId the pos.session of the register
     * @param {Object} [params.context] of the user
     * @param {Object<string, string[]>} [params.jsonFields] see writePacket
     * @returns {Promise<{ written: number, withdrawn: number, deleted: number }>} or a
     *     StorageError (see callServer): what is written stays, the next run goes on from there
     */
    run(params) {
        this._running ??= this._run(params).finally(() => (this._running = null));
        return this._running;
    }

    async _run({ sessionId, context, jsonFields } = {}) {
        if (!Number.isInteger(sessionId)) {
            throw new StorageError("bad_request", "download_catalog expects a session");
        }
        const kept = readCatalog(this.db);
        const inventory = await this.callServer(
            "pos.session",
            "load_catalog_inventory",
            [[sessionId]],
            context
        );
        if (!inventory?.["product.template"]?.[0].length) {
            // Never empty: it has at least the tip product. An access right lost must not empty
            // the register
            throw new StorageError("server_error", "The server listed no product");
        }
        await this._addOthers(sessionId, context, kept, inventory);
        const { missing, gone } = compareInventory(kept, inventory);
        const { withdrawn, deleted, parents } = withdraw(this.db, gone);
        const count = (changes) =>
            Object.values(changes).reduce((sum, { length }) => sum + length, 0);
        const total = { written: 0, withdrawn: count(withdrawn), deleted: count(deleted) };
        if (total.withdrawn || total.deleted) {
            this.onChange({ changed: {}, withdrawn, deleted });
        }

        // The pricelists and the products after what belongs to them: which ones changed is then
        // known (see PARENTS)
        const last = new Map();
        for (const [parent] of Object.values(PARENTS).reverse()) {
            last.set(parent, missing.get(parent) || []);
            missing.delete(parent);
        }
        const download = async (packet) => {
            const records = await this.callServer(
                "pos.session",
                "load_catalog_records",
                [[sessionId], packet],
                context
            );
            const written = writePacket(this.db, records, jsonFields);
            const changed = {};
            for (const [model, ids] of Object.entries(written)) {
                total.written += ids.length;
                const concerned = records[model].filter((record) =>
                    concernsPage(kept, model, record)
                );
                if (concerned.length) {
                    changed[model] = concerned.map(({ id }) => id);
                }
            }
            if (Object.keys(changed).length) {
                this.onChange({ changed, withdrawn: {}, deleted: {} });
            }
            return records;
        };
        for (const packet of cutPackets(missing)) {
            const records = await download(packet);
            for (const [model, [parent, field]] of Object.entries(PARENTS)) {
                const ids = (records[model] || []).map((record) => record[field]);
                parents.set(parent, new Set([...(parents.get(parent) || []), ...ids]));
            }
        }
        for (const [model, ids] of last) {
            const listed = new Set(inventory[model]?.[0]);
            const changed = [...(parents.get(model) || [])].filter((id) => listed.has(id));
            last.set(model, kept.has(model) ? [...new Set([...ids, ...changed])] : []);
        }
        for (const packet of cutPackets(last)) {
            await download(packet);
        }
        return total;
    }

    /**
     * Adds to the inventory the products it does not list, but that can still be sold: the
     * register got them from the server when they were scanned, e.g. those of a category it does
     * not show. They are only asked for when there are some, and not withdrawn already.
     */
    async _addOthers(sessionId, context, kept, inventory) {
        const listed = new Set(inventory["product.template"][0]);
        const withdrawn = new Set(
            this.db.selectValues(
                "SELECT id FROM withdrawn_records WHERE model = 'product.template'"
            )
        );
        const others = [...(kept.get("product.template")?.keys() || [])].filter(
            (id) => !listed.has(id) && !withdrawn.has(id)
        );
        if (!others.length) {
            return;
        }
        const added = await this.callServer(
            "pos.session",
            "load_catalog_inventory",
            [[sessionId], others],
            context
        );
        for (const [model, [ids, dates]] of Object.entries(added)) {
            const [allIds, allDates] = (inventory[model] ||= [[], []]);
            const known = new Set(allIds);
            ids.forEach((id, i) => {
                if (!known.has(id)) {
                    allIds.push(id);
                    allDates.push(dates[i]);
                }
            });
        }
    }
}
