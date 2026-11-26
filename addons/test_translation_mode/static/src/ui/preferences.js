/**
 * The preferences of the user in translate mode.
 * They are stored in localStorage, so they are kept from one page to the next.
 */
import { browser } from "@web/core/browser/browser";

/**
 * The preferences by name.
 * Each has its localStorage key, and the value used until the user chooses one.
 */
const PREFERENCES = {
    panelOpen: { key: "test_translation_mode.panel_open", default: true },
    hoverCards: { key: "test_translation_mode.hover_cards", default: true },
    /** Whether every text needing attention is outlined. */
    outlineAll: { key: "test_translation_mode.outline_all", default: false },
    warningDismissed: { key: "test_translation_mode.warning_dismissed", default: false },
};

/**
 * @param {keyof PREFERENCES} name
 * @returns {boolean}
 */
export function loadPreference(name) {
    const { key, default: defaultValue } = PREFERENCES[name];
    const value = browser.localStorage.getItem(key);
    return value === null ? defaultValue : value === "1";
}

/**
 * @param {keyof PREFERENCES} name
 * @param {boolean} value
 */
export function savePreference(name, value) {
    browser.localStorage.setItem(PREFERENCES[name].key, value ? "1" : "0");
}
