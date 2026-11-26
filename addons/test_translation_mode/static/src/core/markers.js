/**
 * Invisible markers identify the translatable term a string comes from.
 *
 * A marker is the LANGUAGE TAG character (U+E0001) followed by the 16 hexadecimal digits
 * of the term id, each written as its tag character (U+E0030-U+E0039, U+E0061-U+E0066).
 * Tag characters are default-ignorable, so browsers draw nothing for them.
 * U+E0001 is deprecated and unused in real text, but the other tag characters appear in some emoji flags.
 *
 * The term id is the 64-bit FNV-1a hash of `module + "\0" + source` in UTF-8.
 * The server computes the same ids, in tools/markers.py.
 */
import { markup } from "@odoo/owl";
import { TranslatedString } from "@web/core/l10n/translation";
import { isMarkup } from "@web/core/utils/html";
import { patch } from "@web/core/utils/patch";
import { translateMode } from "./mode";

// -----------------------------------------------------------------------------
// Format
// -----------------------------------------------------------------------------

const TAG_OFFSET = 0xe0000;
export const MARKER_START = String.fromCodePoint(TAG_OFFSET + 1);
const HEX_DIGITS = "0123456789abcdef";
const HEX_TO_TAG = Object.fromEntries(
    [...HEX_DIGITS].map((c) => [c, String.fromCodePoint(TAG_OFFSET + c.charCodeAt(0))])
);
const TAG_DIGITS = Object.values(HEX_TO_TAG).join("");
/**
 * The size of the cache of the term ids, as TERM_CACHE_SIZE in tools/markers.py.
 * Computing an id costs a few microseconds, so the cache only needs to hold the terms in use.
 */
const TERM_CACHE_SIZE = 10000;

const encoder = new TextEncoder();
/**
 * The ids of the terms, least recently used first (a Map keeps the order of insertion).
 * @type {Map<string, string>}
 */
const idCache = new Map();

/**
 * The terms marked in the browser, by the JavaScript. Each term id maps to [module, source].
 * @type {Map<string, [string, string]>}
 */
export const browserMarkedTerms = new Map();

/**
 * The id of a term, in 16 hexadecimal digits (see the top of this file).
 *
 * @param {string} module
 * @param {string} source
 */
export function makeTermId(module, source) {
    const key = `${module}\0${source}`;
    let id = idCache.get(key);
    if (id) {
        // Moved to the end, as the most recently used.
        idCache.delete(key);
    } else {
        // 64-bit FNV-1a.
        const fnvPrime = 0x100000001b3n;
        const mask64 = 0xffffffffffffffffn;
        let h = 0xcbf29ce484222325n; // FNV offset basis.
        for (const byte of encoder.encode(key)) {
            h = ((h ^ BigInt(byte)) * fnvPrime) & mask64;
        }
        id = h.toString(16).padStart(16, "0");
        if (idCache.size >= TERM_CACHE_SIZE) {
            idCache.delete(idCache.keys().next().value);
        }
    }
    idCache.set(key, id);
    return id;
}

/**
 * The marker of a term. The term is also recorded in browserMarkedTerms.
 * The server learns its source from there when the term is in no .pot file.
 *
 * @param {string} module
 * @param {string} source
 */
export function makeMarker(module, source) {
    const id = makeTermId(module, source);
    browserMarkedTerms.set(id, [module, source]);
    let marker = MARKER_START;
    for (const digit of id) {
        marker += HEX_TO_TAG[digit];
    }
    return marker;
}

// -----------------------------------------------------------------------------
// Marking
// -----------------------------------------------------------------------------
// The texts translated in the browser, by _t.

/**
 * The module given to the translated strings by default, as DEFAULT_MODULE
 * in @web/core/l10n/translation (not exported). TranslatedString keeps it in its `context`.
 */
const DEFAULT_MODULE = "base";

// _t has no hook to change the texts it returns, so TranslatedString is patched.
// Its valueOf gives the translated text.
patch(TranslatedString.prototype, {
    valueOf() {
        const value = super.valueOf();
        if (!translateMode.active || !value) {
            return value;
        }
        // The source, before translation and substitutions.
        const source = String.prototype.valueOf.call(this);
        if (source.includes(MARKER_START)) {
            // A text already translated and marked by the server, that some code passes to _t
            // again, e.g. _t(order.preset_id.name) in pos_restaurant.
            // Marking it would use the translation as source.
            return value;
        }
        if (this.context === DEFAULT_MODULE && value === source) {
            // The same case, when the server did not mark the text and the code has no module
            // (not transpiled, or an inline xml template). It comes back untranslated,
            // and can't be told apart from an untranslated term of base, so neither is marked.
            // Both are found by their text.
            return value;
        }
        const marker = makeMarker(this.context, source);
        // With markup substitutions, _t returns markup.
        // It must stay markup, or its HTML would be shown as text. The marker holds no HTML.
        return isMarkup(value) ? markup`${marker}${value}` : marker + value;
    },
});

// -----------------------------------------------------------------------------
// Reading
// -----------------------------------------------------------------------------
// The terms marked in the texts of the page.

const TAG_TO_HEX = Object.fromEntries(Object.entries(HEX_TO_TAG).map(([hex, tag]) => [tag, hex]));
/** A marker, as a regular expression source (unicode mode). */
export const MARKER_PATTERN = `${MARKER_START}[${TAG_DIGITS}]{16}`;
const MARKER_RE = new RegExp(`${MARKER_START}([${TAG_DIGITS}]{16})`, "gu");

/**
 * @param {string} text
 * @returns {string[]} the ids of the terms marked in the text
 */
export function extractTermIds(text) {
    const ids = [];
    for (const match of text.matchAll(MARKER_RE)) {
        let id = "";
        for (const tag of match[1]) {
            id += TAG_TO_HEX[tag];
        }
        ids.push(id);
    }
    return ids;
}

// -----------------------------------------------------------------------------
// Stripping
// -----------------------------------------------------------------------------
// The texts leaving the page (clipboard, exports...) never hold markers.

/**
 * Markers, including incomplete ones. A marked text may have been cut by the code showing it
 * (e.g. truncated with an ellipsis). JavaScript cuts strings by UTF-16 code units,
 * possibly in the middle of a tag character (a pair of surrogates,
 * \uDB40 followed by \uDC00-\uDC7F). So the expression works on code units,
 * and also removes a dangling \uDB40. Other tag characters are kept,
 * because some emoji flags use them.
 */
const STRIP_RE =
    /\uDB40\uDC01(?:\uDB40[\uDC30-\uDC39\uDC61-\uDC66]){0,16}|\uDB40(?![\uDC00-\uDC7F])/g;

/**
 * Whether a text may hold a marker, including a cut one (see STRIP_RE).
 * It is a quick check: the other tag characters (in some emoji flags) pass it too.
 *
 * @param {string} text
 */
export function hasMarker(text) {
    return text.includes("\uDB40");
}

/**
 * The text without its markers, including the ones cut (see STRIP_RE).
 *
 * @param {string} text
 */
export function stripMarkers(text) {
    return hasMarker(text) ? text.replaceAll(STRIP_RE, "") : text;
}

/**
 * Remove the markers from the strings of a JSON-like value, recursively.
 *
 * @template T
 * @param {T} value
 * @returns {T}
 */
export function stripMarkersDeep(value) {
    if (typeof value === "string") {
        return stripMarkers(value);
    }
    if (Array.isArray(value)) {
        return value.map(stripMarkersDeep);
    }
    if (value && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype) {
        return Object.fromEntries(
            Object.entries(value).map(([key, val]) => [stripMarkers(key), stripMarkersDeep(val)])
        );
    }
    return value;
}
