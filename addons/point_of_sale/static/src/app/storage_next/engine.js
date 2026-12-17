/**
 * Storage engine switch: "legacy" (IndexedDB, unchanged) or "new" (the architecture of
 * storage_next). Removed once the new architecture replaces the legacy one.
 *
 * Priority: the `pos_storage` URL parameter (development, kept for the tab), then the
 * `point_of_sale.storage_engine` system parameter given by the server in the page, then
 * "legacy".
 */

const STORAGE_ENGINES = ["legacy", "new"];
/** The sessionStorage key of the development override (?pos_storage=) */
const STORAGE_ENGINE_DEV_KEY = "pos_storage_engine";

/**
 * The storage engine the PoS runs on.
 *
 * @param {Object} [sources] where the engine is read, the page's by default
 * @param {string} [sources.search] the query string of the URL
 * @param {Storage} [sources.storage] where the development override is kept
 * @param {string} [sources.serverValue] the system parameter, as given by the server
 * @returns {"legacy" | "new"}
 */
export function getStorageEngine({
    search = window.location.search,
    storage = window.sessionStorage,
    serverValue = odoo.storage_engine,
} = {}) {
    let override = null;
    try {
        const fromUrl = new URLSearchParams(search).get("pos_storage");
        if (STORAGE_ENGINES.includes(fromUrl)) {
            // The PoS changes its URL while navigating: kept for the tab, so that a reload
            // keeps the engine, and forgotten with the tab, so that no register stays on a
            // test engine without anyone knowing.
            storage.setItem(STORAGE_ENGINE_DEV_KEY, fromUrl);
        }
        override = storage.getItem(STORAGE_ENGINE_DEV_KEY);
    } catch {
        // Storage unavailable: no development override
    }
    const engine = override || serverValue || "legacy";
    if (!STORAGE_ENGINES.includes(engine)) {
        console.warn(`Unknown PoS storage engine "${engine}", using "legacy"`);
        return "legacy";
    }
    return engine;
}
