/**
 * Flow of the product screen: the products of a category, or of all of them, are found and
 * sorted by the worker in the local database (worker/catalog.js), page by page. Those missing
 * in memory are loaded before they are shown.
 *
 * As for the searches (see search.js), the screen asks while it renders and cannot wait: it
 * shows what is in memory until the worker answers.
 */
import { WorkerSearch } from "@point_of_sale/app/storage_next/flows/search";

/** How many products the screen shows per page: as many as the PoS shows at most */
export const PRODUCT_PAGE = 100;

/** The products of the category shown, and how many pages of them */
export class ProductPages {
    /**
     * @param {Object} params see WorkerSearch
     * @param {(answer: Object) => Promise<void>} params.load called with each answer of the
     *     worker (see listProducts) before it is shown: loads the products missing in memory
     */
    constructor({ load, ...params }) {
        this._scrolled = { category: null, pages: 1 };
        this._answers = new WorkerSearch({
            ...params,
            request: async (storage, { category, ...query }) => {
                const answer = await storage.request("list_products", query);
                await load(answer);
                return { ...answer, category, limit: query.limit };
            },
        });
    }

    /**
     * The products of a category, asked to the worker the first time.
     *
     * @param {number} category its id; 0: no category selected
     * @param {Object} params see listProducts of worker/catalog.js, without the limit
     * @returns {?{ groups: Object[], current: boolean }} the last answer: for this category
     *     (current), or for the one shown before; null: no answer yet, or none will come
     */
    get(category, params) {
        const limit = PRODUCT_PAGE * this._pages(category);
        const answer = this._answers.results({ category, ...params, limit });
        return answer ? { groups: answer.groups, current: answer.category === category } : null;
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
