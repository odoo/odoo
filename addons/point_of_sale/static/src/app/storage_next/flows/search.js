/**
 * Flow of the product search: the word typed is searched by the worker, in the full-text
 * index of the local database (worker/search.js), rather than in every product in memory.
 *
 * The screen asks for the products of a word while it renders (getProductsBySearchWord,
 * see switch.js), and cannot wait: the first time it gets a word, the search is sent to the
 * worker, and what was shown before stays on screen; once the worker answers, the screen is
 * rendered again with the products found. Without the storage, or if it fails, the PoS
 * searches in memory as before.
 */
import { proxy } from "@odoo/owl";

/** Searches the products through the worker, one word at a time */
export class ProductSearch {
    /**
     * @param {Object} params
     * @param {Promise<?import("../client/storage_client").StorageClient>} params.storage
     *     null: the PoS searches in memory
     * @param {() => Promise<void>} [params.prepare] waited for before each search, e.g. the
     *     writes of the products still noted (ServerCache.flush): the index then holds what
     *     is in memory; if it rejects, the PoS searches in memory from then on
     * @param {() => boolean} [params.isReady] false: the PoS searches in memory meanwhile
     */
    constructor({ storage, prepare = async () => {}, isReady = () => true }) {
        this.storage = storage;
        this.prepare = prepare;
        this.isReady = isReady;
        // Read while the screen renders: changed when the results change, it renders again
        this.state = proxy({ version: 0 });
        this._word = null; // the word last asked
        this._stale = false; // the products changed since the word was asked
        this._shown = null; // { word, ids } the last results received
        this._request = 0;
        this._unavailable = false;
    }

    /**
     * The products of a word, as the worker found and sorted them. Asks the worker the first
     * time it gets a word, or once the products changed.
     *
     * @param {string} word normalized, as the PoS normalizes the text it searches
     * @returns {number[]|null|undefined} the ids of the products found, in order: those of
     *     the word, or while they come, those of the word shown before; null while they come
     *     and no word was shown before (the products are shown as they are); undefined when
     *     the search cannot go through the worker (the PoS searches in memory)
     */
    results(word) {
        this._subscribe();
        if (this._unavailable || !this.isReady()) {
            return undefined;
        }
        if (word !== this._word || this._stale) {
            this._ask(word);
        }
        return this._shown ? this._shown.ids : null;
    }

    /** Reads the version of the results: the screen rendering them renders again on a change */
    _subscribe() {
        return this.state.version;
    }

    /** No word is searched any more: the next word shows the products as they are meanwhile */
    clear() {
        this._word = null;
        this._shown = null;
    }

    /** The products changed: the word searched is asked again at the next render */
    markStale() {
        this._stale = true;
        this.state.version++;
    }

    /** Sends the search; a late answer for an older word is dropped */
    async _ask(word) {
        this._word = word;
        this._stale = false;
        const request = ++this._request;
        try {
            const storage = await this.storage;
            if (!storage) {
                this._unavailable = true;
            } else {
                await this.prepare();
                const ids = await storage.request("search_products", { query: word });
                if (request !== this._request) {
                    return;
                }
                this._shown = { word, ids };
            }
        } catch (error) {
            console.warn(
                "[PoS storage: new] The product search failed, the PoS searches in memory:",
                error
            );
            this._unavailable = true;
        }
        this.state.version++;
    }
}
