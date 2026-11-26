import { rpcBus } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { escapeRegExp } from "@web/core/utils/strings";
import { session } from "@web/session";
import { MARKER_START, makeTermId } from "../core/markers";

/**
 * Unmarked texts may still come from a term.
 * E.g. a value copied from a translated one, or a text translated without its module.
 * They are looked up by their text (see `resolve_texts`), unless they are data
 * (record names and values, user content...).
 * Data is recognized as the server strings (received in RPC results),
 * and the texts of the containers of user content.
 */

/** Prefix of the ids of the unmarked texts, which are never sent to `resolve_terms`. */
const UNMARKED_PREFIX = "unmarked-";

/**
 * Containers of what the web client renders.
 * These are its navbar, actions and main components (dialogs, popovers...),
 * and the screens of the Point of Sale. Anything else in the page was added by something else,
 * e.g. browser extensions.
 */
const WEB_CLIENT_SELECTOR = ".o_navbar, .o_action_manager, .o-main-components-container, .pos";

/** Containers of user content, whose texts are not looked up. */
const DATA_CONTAINER_SELECTOR = [
    "script",
    "style",
    "noscript",
    "textarea",
    "pre",
    "code",
    "[contenteditable='true']",
    ".odoo-editor-editable",
    ".o_field_html",
    ".o-mail-Message-body",
    ".o_readonly", // html viewer
].join(", ");

/** The number of server strings of RPC results remembered. The oldest are forgotten first. */
export const MAX_RPC_SERVER_STRINGS = 50000;
/**
 * Longer server strings are not remembered, to bound the memory they take
 * (MAX_RPC_SERVER_STRINGS of them). These are mostly contents, e.g. HTML fields.
 */
const MAX_SERVER_STRING_LENGTH = 1000;
/** Keys of RPC results holding something else than data. */
const NON_DATA_KEYS = new Set(["arch"]);

/**
 * The server strings received with the page, never forgotten.
 * "Odoo" is shown everywhere (e.g. in the tab title) but is not a term.
 *
 * @type {Set<string>} normalized
 */
const pageServerStrings = new Set(["Odoo"]);
/** @type {Set<string>} the server strings received in RPC results, normalized */
const rpcServerStrings = new Set();

/** Whether a text has a letter, in any script. */
const HAS_LETTER_RE = /\p{L}/u;
/** Whether a text has two letters or more. */
const HAS_TWO_LETTERS_RE = /\p{L}.*\p{L}/su;
/** Texts that are data, not translatable terms. */
const DATA_RES = [
    // An email.
    /@/,
    // A url.
    /:\/\/|^www\./,
    // A technical name, e.g. sale.order.
    /^[\w.]+\.\w+$/,
    // An acronym or a code, e.g. a currency.
    /^[A-Z0-9_.-]{1,5}$/,
    // A single word with digits, e.g. a reference or a version.
    /^\S*\d\S*$/u,
];
/**
 * How deep the values received from the server are walked.
 * The walk is recursive, and a JSON value can be nested without limit
 * (e.g. the data of a spreadsheet). Records and their relations are only a few levels deep.
 */
const MAX_SERVER_VALUE_DEPTH = 12;

/**
 * @param {string} text
 */
export function normalizeText(text) {
    return text.replace(/\s+/g, " ").trim();
}

/**
 * Add the strings of a value received from the server to `strings`.
 *
 * @param {unknown} value
 * @param {Set<string>} strings
 * @param {number} [depth]
 */
function collectServerStrings(value, strings, depth = 0) {
    if (depth > MAX_SERVER_VALUE_DEPTH) {
        return;
    }
    if (typeof value === "string") {
        if (
            value.length <= MAX_SERVER_STRING_LENGTH &&
            HAS_LETTER_RE.test(value) &&
            !value.includes(MARKER_START)
        ) {
            strings.add(normalizeText(value));
        }
    } else if (Array.isArray(value)) {
        for (const item of value) {
            collectServerStrings(item, strings, depth + 1);
        }
    } else if (value && typeof value === "object") {
        for (const [key, item] of Object.entries(value)) {
            if (!NON_DATA_KEYS.has(key)) {
                collectServerStrings(item, strings, depth + 1);
            }
        }
    }
}

/**
 * @param {unknown} result the result of an RPC
 */
function collectRpcServerStrings(result) {
    collectServerStrings(result, rpcServerStrings);
    // A Set keeps the order of insertion, so the first ones are the oldest.
    for (const text of rpcServerStrings) {
        if (rpcServerStrings.size <= MAX_RPC_SERVER_STRINGS) {
            break;
        }
        rpcServerStrings.delete(text);
    }
}

let collecting = false;

/** @param {CustomEvent} event an RPC:RESPONSE event of the RPC bus */
function onRpcResponse({ detail }) {
    collectRpcServerStrings(detail.result);
}

/**
 * Start recording the server strings. Only called in translate mode.
 */
export function startCollectingServerStrings() {
    if (collecting) {
        return;
    }
    collecting = true;
    rpcBus.addEventListener("RPC:RESPONSE", onRpcResponse);
    collectServerStrings(
        [
            user.name,
            user.login,
            session.db,
            (user.allowedCompaniesWithAncestors || []).map((company) => company.name),
        ],
        pageServerStrings
    );
}

/**
 * Stop recording the server strings, and forget them. Used by the tests.
 */
export function stopCollectingServerStrings() {
    rpcBus.removeEventListener("RPC:RESPONSE", onRpcResponse);
    rpcServerStrings.clear();
    pageServerStrings.clear();
    pageServerStrings.add("Odoo");
    collecting = false;
}

function getLocale() {
    return globalThis.luxon?.Settings.defaultLocale || document.documentElement.lang || undefined;
}

/** @type {Set<string> | null} relative dates formatted by the browser, e.g. "in 3 days" */
let relativeDates = null;

function getRelativeDates() {
    if (!relativeDates) {
        relativeDates = new Set();
        const units = ["second", "minute", "hour", "day", "week", "month", "quarter", "year"];
        for (const numeric of ["auto", "always"]) {
            const format = new Intl.RelativeTimeFormat(getLocale(), { numeric });
            for (const unit of units) {
                // The relative dates the interface shows are within a hundred units.
                for (let value = -100; value <= 100; value++) {
                    relativeDates.add(normalizeText(format.format(value, unit)).toLowerCase());
                }
            }
        }
    }
    return relativeDates;
}

/** @type {RegExp | null} names of months and days, formatted by the browser */
let dateWordsRe = null;

function getDateWordsRe() {
    if (!dateWordsRe) {
        const locale = getLocale();
        const words = new Set();
        const add = (options, dates) => {
            const format = new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" });
            for (const date of dates) {
                words.add(format.format(date).replace(/\.$/, ""));
            }
        };
        // Any year will do. Only the names of the months and days are kept.
        const months = [...Array(12).keys()].map((month) => new Date(Date.UTC(2024, month, 1)));
        const days = [...Array(7).keys()].map((day) => new Date(Date.UTC(2024, 0, day + 1)));
        add({ month: "long" }, months);
        add({ month: "short" }, months);
        add({ weekday: "long" }, days);
        add({ weekday: "short" }, days);
        const escaped = [...words].filter(Boolean).map(escapeRegExp);
        escaped.sort((a, b) => b.length - a.length);
        dateWordsRe = new RegExp(`(?<!\\p{L})(?:${escaped.join("|")})\\.?(?!\\p{L})`, "giu");
    }
    return dateWordsRe;
}

/**
 * Whether an unmarked text is worth looking up by its text.
 * A text translated without being marked (e.g. a copy of a translated value) is then listed
 * with its term. Those matching no term end up ignored.
 * They are mostly data, which can't be told apart reliably.
 *
 * @param {string} text normalized
 * @param {Element} parent element holding the text
 */
export function isLookupCandidate(text, parent) {
    if (!looksTranslatable(text) || parent.closest(DATA_CONTAINER_SELECTOR)) {
        return false;
    }
    // On a page opened directly, only the texts of the web client and of the apps
    // (Point of Sale...) are looked up. The pages rendered by the server mark their own texts,
    // and the rest is mostly user content.
    if (parent.ownerDocument === document) {
        // The self-ordering app of the Point of Sale mounts its pages right in the body,
        // without a container of its own. The whole page is the app.
        const isSelfOrderApp = odoo.loader.modules.has("@pos_self_order/app/self_order_index");
        return isSelfOrderApp || Boolean(parent.closest(WEB_CLIENT_SELECTOR));
    }
    // For pages shown in iframes (e.g. the website), only their header and footer are looked up.
    // The rest is mostly user content.
    return Boolean(parent.closest("header, footer"));
}

/**
 * @param {string} text normalized
 */
function looksTranslatable(text) {
    if (text.length < 2 || !HAS_TWO_LETTERS_RE.test(text)) {
        return false;
    }
    // Texts received from the server are data (names, values...), never looked up by their text.
    if (pageServerStrings.has(text) || rpcServerStrings.has(text)) {
        return false;
    }
    if (DATA_RES.some((re) => re.test(text))) {
        return false;
    }
    // Skip relative dates, formatted by the browser.
    if (getRelativeDates().has(text.toLowerCase())) {
        return false;
    }
    // Skip dates and numbers, formatted by the browser.
    const rest = text.replace(getDateWordsRe(), "").replace(/[\d\s\p{P}\p{S}]/gu, "");
    return rest.length >= 2;
}

/**
 * @param {string} text normalized
 */
export function getUnmarkedId(text) {
    return UNMARKED_PREFIX + makeTermId("", text);
}
