/**
 * Flow of the catalog: the worker keeps all of it in the local database, straight from the
 * server (worker/download.js). The page starts it, and follows what it changes among the records
 * in memory: the products and price rules the cashier uses are read again from the local
 * database. The lines of the orders keep their prices.
 */
import { CATALOG_MODELS } from "@point_of_sale/app/storage_next/protocol/catalog";
import { getJsonFields } from "@point_of_sale/app/storage_next/flows/orders";

/** The models hidden once withdrawn (see withdraw of worker/download.js): read again too */
const HIDDEN_MODELS = ["product.product", "product.template"];

/** What a record may point to a product with: it is loaded with the products in memory */
const PRODUCT_FIELDS = { product_tmpl_id: "product.template", product_id: "product.product" };

/** ms after the PoS is shown before the catalog is checked: the screen first */
export const START_DELAY = 1_000;
/** ms between two checks when the network comes back: a bad network comes and goes */
export const CHECK_INTERVAL = 15 * 60_000;

/** Starts the download of the catalog, and brings what it changes in memory */
export class CatalogDownload {
    /**
     * @param {Object} params
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.storage
     * @param {import("./boot").ServerCache} params.cache
     * @param {Object} params.models the models of the PoS (PosDataPlugin.models)
     * @param {() => Object} params.getRelations the fields of each model
     * @param {(records: Object<string, Object[]>) => Promise<void>} params.load loads in memory
     *     records of the local database, with those they need
     * @param {(model: string, ids: number[]) => void} params.remove takes records out of memory
     * @param {() => void} params.onChange called once a download changed the local database
     */
    constructor({ storage, cache, models, getRelations, load, remove, onChange }) {
        this.storage = storage;
        this.cache = cache;
        this.models = models;
        this.getRelations = getRelations;
        this.load = load;
        this.remove = remove;
        this.onChange = onChange;
        this._applying = Promise.resolve();
        this._isListening = false;
        this._checkedAt = null; // when the last complete check ended
    }

    /**
     * Whether the catalog must be checked when the network comes back: the last check failed, or
     * is old.
     *
     * @returns {boolean}
     */
    get isDue() {
        return this._checkedAt === null || Date.now() - this._checkedAt >= CHECK_INTERVAL;
    }

    /**
     * Compares the catalog with the server, and downloads what changed. What the page has still
     * to write goes first: the worker must know it.
     *
     * @param {Object} params
     * @param {number} params.sessionId the pos.session of the register
     * @param {Object} params.context of the user
     * @returns {Promise<?{ written: number, withdrawn: number, deleted: number }>} null when it
     *     could not (offline, no storage...): the next one goes on from there. Never rejects
     */
    async run({ sessionId, context }) {
        try {
            const storage = await this.storage;
            if (!storage) {
                return null;
            }
            if (!this._isListening) {
                this._isListening = true;
                storage.on("catalog_changed", (changes) => {
                    this._applying = this._applying.then(() => this._apply(changes));
                });
            }
            await this.cache.prepareTables(CATALOG_MODELS);
            await this.cache.flush();
            const relations = this.getRelations();
            const result = await storage.request("download_catalog", {
                sessionId,
                // Plain values: a proxy cannot be sent
                context: JSON.parse(JSON.stringify(context)),
                jsonFields: Object.fromEntries(
                    CATALOG_MODELS.map((model) => [model, getJsonFields(relations[model])])
                ),
            });
            await this._applying;
            this._checkedAt = Date.now();
            if (result.written || result.withdrawn || result.deleted) {
                this.onChange();
            }
            return result;
        } catch (error) {
            console.warn("[PoS storage: new] The catalog could not be downloaded:", error);
            return null;
        }
    }

    /**
     * Brings a change of the worker in memory: what is there, and what points to a product that
     * is there (a new price rule, a new variant). The rest is read when it is needed. Never
     * rejects.
     */
    async _apply({ changed, withdrawn, deleted }) {
        const isLoaded = (model, id) => Boolean(id && this.models[model]?.get(id));
        try {
            for (const [model, ids] of Object.entries(deleted)) {
                this.remove(
                    model,
                    ids.filter((id) => isLoaded(model, id))
                );
            }
            const hidden = HIDDEN_MODELS.filter((model) => withdrawn[model]).map((model) => [
                model,
                withdrawn[model].filter((id) => isLoaded(model, id)),
            ]);
            const requests = [...Object.entries(changed), ...hidden]
                .filter(([, ids]) => ids.length)
                .map(([model, values]) => ({ model, field: "id", values }));
            if (!requests.length) {
                return;
            }
            const answers = await this.cache.find(requests);
            const records = {};
            requests.forEach(({ model }, index) => {
                const isForAll = (record) =>
                    model === "product.pricelist.item" &&
                    !record.product_tmpl_id &&
                    !record.product_id;
                const wanted = answers[index].filter(
                    (record) =>
                        isLoaded(model, record.id) ||
                        Object.entries(PRODUCT_FIELDS).some(([field, product]) =>
                            isLoaded(product, record[field])
                        ) ||
                        isForAll(record)
                );
                if (wanted.length) {
                    records[model] = (records[model] || []).concat(wanted);
                }
            });
            if (Object.keys(records).length) {
                await this.load(records);
            }
        } catch (error) {
            console.warn("[PoS storage: new] A change of the catalog was not loaded:", error);
        }
    }
}
