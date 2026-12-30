/**
 * Flow of the product screen: the products of a category, or of all of them, are found and
 * sorted by the worker in the local database (worker/catalog.js), page by page. Those missing
 * in memory are loaded before they are shown.
 *
 * As for the searches (see search.js), the screen asks while it renders and cannot wait. It
 * keeps what it shows until the worker answers, a few ms later, to be drawn once; if the worker
 * is late (e.g. it writes a part of the catalog), it shows what is in memory meanwhile.
 */
import { WorkerSearch } from "@point_of_sale/app/storage_next/flows/search";

/** How many products the screen shows per page: as many as the PoS shows at most */
export const PRODUCT_PAGE = 100;

/** ms the screen waits for the products of a category before it shows those in memory */
export const LATE_DELAY = 100;

/** The products of the category shown, and how many pages of them */
export class ProductPages {
    /**
     * @param {Object} params see WorkerSearch
     * @param {(answer: Object) => Promise<() => void>} params.load called with each answer of
     *     the worker (see listProducts) before it is shown: reads the products missing in memory,
     *     and gives what loads them
     */
    constructor({ load, ...params }) {
        this._scrolled = { category: null, pages: 1 };
        this._waiting = { category: null, isLate: false, timer: null };
        this._answers = new WorkerSearch({
            ...params,
            request: async (storage, { category, ...query }, onShow) => {
                const answer = await storage.request("list_products", query);
                onShow(await load(answer));
                return { ...answer, category, limit: query.limit };
            },
        });
    }

    /**
     * The products of a category, asked to the worker the first time.
     *
     * @param {number} category its id; 0: no category selected
     * @param {Object} params see listProducts of worker/catalog.js, without the limit
     * @returns {?{ groups: Object[], current: boolean, isLate: boolean }} the last answer: for
     *     this category (current), or for the one shown before, late once it is waited for
     *     LATE_DELAY ms; null: no answer yet, or none will come
     */
    get(category, params) {
        const limit = PRODUCT_PAGE * this._pages(category);
        const answer = this._answers.results({ category, ...params, limit });
        if (!answer) {
            return null;
        }
        const current = answer.category === category;
        this._waitFor(current ? null : category);
        return { groups: answer.groups, current, isLate: this._waiting.isLate };
    }

    /**
     * Notes the category waited for (null: none any more): it is late after LATE_DELAY ms, and
     * the screen renders again.
     */
    _waitFor(category) {
        if (this._waiting.category === category) {
            return;
        }
        clearTimeout(this._waiting.timer);
        const waiting = { category, isLate: false, timer: null };
        if (category !== null) {
            waiting.timer = setTimeout(() => {
                waiting.isLate = true;
                this._answers.refresh();
            }, LATE_DELAY);
        }
        this._waiting = waiting;
    }

    /**
     * Asks one more page of a category, once the page before is shown and others follow.
     *
     * @param {number} category
     */
    next(category) {
        const pages = this._pages(category);
        const shown = this._answers.shown;
        if (
            shown?.category === category &&
            shown.limit === PRODUCT_PAGE * pages &&
            shown.groups.some(({ more }) => more)
        ) {
            this._scrolled = { category, pages: pages + 1 };
            this._answers.markStale();
        }
    }

    /** The products changed: they are asked again at the next render */
    markStale() {
        this._answers.markStale();
    }

    /** Another category starts again at one page */
    _pages(category) {
        return this._scrolled.category === category ? this._scrolled.pages : 1;
    }
}
