/**
 * Whether the page is in translate mode. In translate mode, its texts are marked,
 * and the panel and the hover cards are shown.
 */
import { session } from "@web/session";

// An object, so that other modules can set it: an imported binding can't be assigned.
// The loader sets it again from the debug mode of the env (see loader.js).
// It is the same in a page, but the unit tests set their own.
export const translateMode = {
    active: isTranslateMode(globalThis.odoo?.debug),
};

/**
 * Whether the page is in translate mode, by its debug mode or the one of its session.
 * The module loader clears the debug mode of the page when it is not in the URL
 * (e.g. the self-ordering kiosk opened in a new tab), but the session keeps it.
 * Pages without session info (the attendance kiosk) get it from boot/session_debug.js.
 *
 * @param {string} [debug] the debug mode of the page
 */
export function isTranslateMode(debug) {
    return (
        isTranslateDebug(debug) ||
        isTranslateDebug(session.bundle_params?.debug) ||
        isTranslateDebug(globalThis.odoo?.__translate_mode_session_debug__)
    );
}

/**
 * Whether a debug mode (e.g. "assets,translate") holds translate mode.
 *
 * @param {string} [debug]
 */
function isTranslateDebug(debug) {
    return (debug || "").split(",").includes("translate");
}
