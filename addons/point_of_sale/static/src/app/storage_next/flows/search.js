/**
 * Flow of the searches of the products and customers: the word typed is searched by the
 * worker, in the full-text indexes of the local database (worker/search.js), rather than in
 * every record in memory.
 *
 * The screen asks for the records of a word while it renders (see switch.js), and cannot
 * wait: the first time it gets a word, the search is sent to the worker, and what was shown
 * before stays on screen; once the worker answers, the screen is rendered again with the
 * records found. Without the storage, or if it fails, the PoS searches in memory as before.
 */
import { proxy } from "@odoo/owl";
import { localeCompare } from "@web/core/l10n/utils";

/** Searches records through the worker, one search at a time */
export class WorkerSearch {
    /**
     * @param {Object} params
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.storage
     *     null: the PoS searches in memory
     * @param {(storage: Object, query: any, onShow: (apply: () => void) => void) =>
     *     Promise<any>} params.request sends a search to the worker, and gives what the screen
     *     gets. What it gives to onShow is run just before the screen gets it: the records found
     *     are loaded in memory with their list, and the screen is drawn once
     * @param {() => Promise<void>} [params.prepare] waited for before each search, e.g. the
     *     writes still noted (ServerCache.flush): the index then holds what is in memory; if
     *     it rejects, the PoS searches in memory from then on
     * @param {() => boolean} [params.isReady] false: the PoS searches in memory meanwhile
     */
    constructor({ storage, request, prepare = async () => {}, isReady = () => true }) {
        this.storage = storage;
        this.request = request;
        this.prepare = prepare;
        this.isReady = isReady;
        // Read while the screen renders: changed when the results change, it renders again
        this.state = proxy({ version: 0 });
        this._key = null; // the search last asked
        this._stale = false; // the records changed since it was asked
        this._shown = null; // { key, result } the last results received
        this._request = 0;
        this._unavailable = false;
    }

    /**
     * The results of a search. Asks the worker the first time it gets the search, or once
     * the records changed.
     *
     * @param {any} query what is searched: sent to `request`; two searches are the same when
     *     their JSON is
     * @returns {any|null|undefined} what `request` gave: for this search, or while it comes,
     *     for the search shown before; null while it comes and no search was shown before;
     *     undefined when the search cannot go through the worker (the PoS searches in memory)
     */
    results(query) {
        this._subscribe();
        if (this._unavailable || !this.isReady()) {
            return undefined;
        }
        const key = JSON.stringify(query);
        if (key !== this._key || this._stale) {
            // A plain copy: the values of the records are proxies, which cannot be sent
            this._ask(key, JSON.parse(key));
        }
        return this._shown ? this._shown.result : null;
    }

    /** The last results received, whatever the search; does not make the screen render again */
    get shown() {
        return this._shown?.result;
    }

    /** Reads the version of the results: the screen rendering them renders again on a change */
    _subscribe() {
        return this.state.version;
    }

    /** No search is shown any more: the next one shows what is in memory meanwhile */
    clear() {
        this._key = null;
        this._shown = null;
    }

    /** Makes the screen render again, without asking the search again */
    refresh() {
        this.state.version++;
    }

    /** The records changed: the search is asked again at the next render */
    markStale() {
        this._stale = true;
        this.state.version++;
    }

    /** Sends the search; a late answer for an older one is dropped */
    async _ask(key, query) {
        this._key = key;
        this._stale = false;
        const request = ++this._request;
        try {
            const storage = await this.storage;
            if (!storage) {
                this._unavailable = true;
            } else {
                await this.prepare();
                let apply;
                const result = await this.request(storage, query, (fn) => (apply = fn));
                if (request !== this._request) {
                    return;
                }
                apply?.();
                this._shown = { key, result };
            }
        } catch (error) {
            console.warn("[PoS storage: new] A search failed, the PoS searches in memory:", error);
            this._unavailable = true;
        }
        this.state.version++;
    }
}

/**
 * The search of the products: the ids of the products whose text contains the word, sorted
 * as the PoS sorts them in memory. Those the screen shows are loaded first.
 *
 * @param {Object} params see WorkerSearch
 * @param {(ids: number[]) => Promise<() => void>} params.load reads the products that are not in
 *     memory, and gives what loads them
 * @returns {WorkerSearch} its query: { word, ...params }, the word normalized as the PoS
 *     normalizes the text, and what the screen shows (see firstShownProducts of
 *     worker/catalog.js)
 */
export function createProductSearch({ load, ...params }) {
    return new WorkerSearch({
        ...params,
        request: async (storage, { word, ...shownParams }, onShow) => {
            const { ids, shown } = await storage.request("search_products", {
                query: word,
                ...shownParams,
            });
            onShow(await load(shown));
            return ids;
        },
    });
}

/** How many customers the list shows per page of results */
export const PARTNER_PAGE = 50;

/**
 * The query of the customer list for a word, built as PartnerList.getPartners builds it:
 * a number is searched without its spaces, "+", "-" and brackets; "%" stands for anything.
 *
 * @param {string} searchWord normalized
 * @param {number} pages how many pages of results
 * @returns {{ pattern: string, parts: string[], barcode: string, limit: number }}
 */
export function partnerQuery(searchWord, pages) {
    const numberString = searchWord.replace(/[+\s()-]/g, "");
    const patternBase = /^[0-9]+$/.test(numberString) ? numberString : searchWord;
    return {
        pattern: patternBase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/%/g, ".*"),
        parts: patternBase.split("%").filter(Boolean),
        barcode: searchWord,
        limit: PARTNER_PAGE * pages,
    };
}

/**
 * The search of the customers: those the list would find, sorted as the products. The
 * customers found but not in memory are loaded first, from the rows of the worker: the
 * screen gets records.
 *
 * @param {Object} params see WorkerSearch
 * @param {(rows: Object[]) => void} params.load loads in memory the customers of these
 *     rows that are not there yet
 * @param {(id: number) => ?Object} params.getRecord the customer in memory
 * @returns {WorkerSearch} its query: see partnerQuery; its result: { partners, more }
 */
export function createPartnerSearch({ load, getRecord, ...params }) {
    return new WorkerSearch({
        ...params,
        request: async (storage, query) => {
            const { ids, rows, more } = await storage.request("search_partners", query);
            load(rows.filter((row) => !getRecord(row.id)));
            return { partners: ids.map(getRecord).filter(Boolean), more };
        },
    });
}

/** How many customers the list shows at most without a word, as PartnerList */
export const MAX_PARTNERS = 1000;

/**
 * The customers of the list without a word: the first ones of the local database, sorted by
 * name as PartnerList.sortPartners. Only those shown are loaded in memory.
 *
 * @param {Object} params see WorkerSearch
 * @param {(ids: number[]) => Promise<void>} params.load loads in memory the customers that are
 *     not there yet
 * @param {(id: number) => ?Object} params.getRecord the customer in memory
 * @returns {WorkerSearch} its query: { limit } how many to show; its result: { partners, ids },
 *     the customers to show, and the ids of all those the list can show
 */
export function createPartnerPages({ load, getRecord, ...params }) {
    return new WorkerSearch({
        ...params,
        request: async (storage, { limit }) => {
            const partners = await storage.request("list_partners", { limit: MAX_PARTNERS });
            const ids = partners
                .sort((a, b) => localeCompare(a.name, b.name) || a.id - b.id)
                .map(({ id }) => id);
            const shown = ids.slice(0, limit);
            await load(shown.filter((id) => !getRecord(id)));
            return { partners: shown.map(getRecord).filter(Boolean), ids };
        },
    });
}
