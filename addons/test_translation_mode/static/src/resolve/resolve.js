/**
 * This file resolves the terms found in the page.
 * It asks the server (see controllers/resolve.py) for their module, source, translation,
 * state and link on Weblate.
 *
 * The routes are public, because some apps log the user out (e.g. the attendance kiosk).
 * The methods of the models are then out of reach.
 */
import { jsToPyLocale } from "@web/core/l10n/utils";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { browserMarkedTerms } from "../core/markers";
import { getFrames } from "../core/page";

/**
 * @typedef {{
 *  module: string;
 *  source: string;
 *  translation: string;
 *  state: "translated" | "untranslated" | "unknown" | "ignored";
 *  link: string | false;
 *  foundByText?: boolean; found by the text of an unmarked text
 *  alternatives?: number; other terms with the same text, when found by text
 * }} ResolvedTerm
 */

/** The delays before asking again for the terms of a failed call, in ms. */
export const RETRY_DELAY = { min: 1000, max: 30000 };
/**
 * The most terms, or texts, per call: the server refuses more (MAX_TERMS in controllers/resolve.py).
 * Larger scans, e.g. the settings of many apps, are sent in batches.
 */
export const MAX_TERMS_PER_CALL = 5000;

/**
 * Resolves the terms of each scan, each term once.
 *
 * The marked terms are resolved by their id.
 * The unmarked texts are looked up by their text afterwards.
 * The modules of the marked terms of their document are the hints of the lookup.
 * A text not found is most likely data (user content...), so it is "ignored".
 * When a call fails, its terms are asked again at the next scan.
 * A scan is asked for a little later, even if the page doesn't change.
 */
export class TermResolver {
    /** @type {Set<string>} ids of the marked terms asked, or being asked */
    _askedTermIds = new Set();
    /** @type {Set<string>} ids of the unmarked texts looked up, or being looked up */
    _lookedUpTextIds = new Set();
    /** @type {Set<Promise<boolean>>} the calls resolving marked terms, true once they succeed */
    _running = new Set();
    /** The delay before the next retry, in ms. It grows after each failure. */
    _retryDelay = RETRY_DELAY.min;
    _retryTimeout = null;

    /**
     * @param {Record<string, ResolvedTerm>} terms where to write the resolved
     *  terms, by id. A term not there yet is pending.
     * @param {object} [callbacks]
     * @param {() => void} [callbacks.onUpdate] called when terms were written
     * @param {() => void} [callbacks.onRetry] called a while after a call
     *  failed, to scan the page again
     */
    constructor(terms, { onUpdate = () => {}, onRetry = () => {} } = {}) {
        this.terms = terms;
        this.onUpdate = onUpdate;
        this.onRetry = onRetry;
    }

    /** Stop retrying the failed calls. */
    stop() {
        clearTimeout(this._retryTimeout);
    }

    /**
     * Resolve the terms of a scan not resolved yet.
     *
     * @param {import("../scan/scan").ScanResult} scan
     * @returns {Promise<void>} settled once the terms of the scan are resolved,
     *  or their calls failed
     */
    resolveScan({ index, unmarked }) {
        const termIds = [...index.occurrences.keys()].filter(
            (id) => !unmarked.has(id) && !this._askedTermIds.has(id)
        );
        for (const batch of toBatches(termIds)) {
            this._resolveMarkedTerms(batch);
        }
        const lookups = [...unmarked].filter(([id]) => !this._lookedUpTextIds.has(id));
        // Recorded now, not when the call is sent: the next scan may come before,
        // and must not look them up again.
        lookups.forEach(([id]) => this._lookedUpTextIds.add(id));
        // Wait for every marked term to be resolved, this scan's or an earlier one's.
        // Their modules are the hints.
        return Promise.all(this._running).then(() =>
            Promise.all(toBatches(lookups).map((batch) => this._resolveUnmarkedTexts(batch, index)))
        );
    }

    /**
     * @param {string[]} ids
     */
    _resolveMarkedTerms(ids) {
        ids.forEach((id) => this._askedTermIds.add(id));
        // The tracked call never rejects, so that waiting for it never fails. onUpdate is called
        // outside of it: an error there must not stop the later scans.
        const call = fetchTerms(ids).then(
            (result) => {
                Object.assign(this.terms, result);
                this._retryDelay = RETRY_DELAY.min;
                return true;
            },
            () => {
                ids.forEach((id) => this._askedTermIds.delete(id));
                this._retryLater();
                return false;
            }
        );
        this._running.add(call);
        call.then((resolved) => {
            this._running.delete(call);
            if (resolved) {
                this.onUpdate();
            }
        });
    }

    /**
     * @param {[string, { text: string, doc: Document }][]} entries the unmarked
     *  texts, by id
     * @param {import("../scan/scan").TermIndex} index
     */
    async _resolveUnmarkedTexts(entries, index) {
        // The hints are the same for every text of a document,
        // so they are computed once per document.
        const hintsByDoc = new Map();
        const hints = {};
        for (const [, { text, doc }] of entries) {
            if (!hintsByDoc.has(doc)) {
                hintsByDoc.set(doc, getModuleHints(index, this.terms, doc));
            }
            hints[text] = hintsByDoc.get(doc);
        }
        const texts = entries.map(([, { text }]) => text);
        let result;
        try {
            result = await fetchTexts(texts, hints);
        } catch {
            entries.forEach(([id]) => this._lookedUpTextIds.delete(id));
            this._retryLater();
            return;
        }
        this._retryDelay = RETRY_DELAY.min;
        for (const [id, { text }] of entries) {
            this.terms[id] = result[text]
                ? { ...result[text], foundByText: true }
                : { module: "", source: text, translation: "", state: "ignored", link: false };
        }
        this.onUpdate();
    }

    /**
     * Ask for a scan a while after a failed call.
     * Without it, a page that doesn't change would keep its terms pending.
     * The delay doubles after each failure, so that a server that is down isn't flooded.
     */
    _retryLater() {
        clearTimeout(this._retryTimeout);
        this._retryTimeout = setTimeout(() => this.onRetry(), this._retryDelay);
        this._retryDelay = Math.min(this._retryDelay * 2, RETRY_DELAY.max);
    }
}

/**
 * Ask the server about marked terms, by their id (route resolve_terms).
 *
 * @param {string[]} ids
 * @returns {Promise<Record<string, ResolvedTerm>>}
 */
function fetchTerms(ids) {
    // Send the terms marked by the JavaScript of the page and of its iframes.
    // The server can't know their source when they are in no .pot file.
    const termMaps = [browserMarkedTerms, ...getFrameBrowserMarkedTerms(document)];
    const markedTerms = {};
    for (const id of ids) {
        const term = termMaps.find((terms) => terms.has(id))?.get(id);
        if (term) {
            markedTerms[id] = term;
        }
    }
    return rpc(
        "/test_translation_mode/resolve_terms",
        { lang: getTranslationsLang(), term_ids: ids, browser_marked_terms: markedTerms },
        { silent: true }
    );
}

/**
 * Ask the server about unmarked texts, by their text (route resolve_texts).
 *
 * @param {string[]} texts
 * @param {Record<string, string[]>} hints by text, the modules it most likely
 *  comes from (see getModuleHints)
 * @returns {Promise<Record<string, ResolvedTerm>>} for the texts found
 */
function fetchTexts(texts, hints) {
    return rpc(
        "/test_translation_mode/resolve_texts",
        { lang: getTranslationsLang(), texts, hints },
        { silent: true }
    );
}

/**
 * The modules of the terms marked in a document, most frequent first.
 * These are the modules an unmarked text most likely comes from.
 *
 * @param {import("../scan/scan").TermIndex} index
 * @param {Record<string, ResolvedTerm>} terms the resolved terms, by id
 * @param {Document} doc
 * @returns {string[]}
 */
function getModuleHints(index, terms, doc) {
    const counts = new Map();
    for (const [el, ids] of index.elementIds) {
        if (el.ownerDocument !== doc) {
            continue;
        }
        for (const id of ids) {
            const module = terms[id]?.module;
            if (module && !terms[id].foundByText) {
                counts.set(module, (counts.get(module) || 0) + 1);
            }
        }
    }
    // The most frequent first. Ties are ordered by name, so that the hints don't depend on the
    // order of the scan.
    return [...counts]
        .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
        .map(([module]) => module);
}

/**
 * @template T
 * @param {T[]} items
 * @returns {T[][]} the items, in batches of MAX_TERMS_PER_CALL
 */
function toBatches(items) {
    const batches = [];
    for (let i = 0; i < items.length; i += MAX_TERMS_PER_CALL) {
        batches.push(items.slice(i, i + MAX_TERMS_PER_CALL));
    }
    return batches;
}

/**
 * The language to resolve terms in. It is the one of the translations loaded by the page
 * (see the localization service). Frontend apps (e.g. the self-ordering app) have no user context,
 * so their RPCs give no language.
 */
function getTranslationsLang() {
    return jsToPyLocale(user.lang || document.documentElement.getAttribute("lang"));
}

/**
 * The terms marked by the JavaScript of the pages shown in iframes, e.g. the website preview.
 * These pages have their own copy of markers.js.
 *
 * @param {Document} doc
 * @returns {Map<string, [string, string]>[]} the browserMarkedTerms of the
 *  frames of doc, at any depth. Each maps a term id to [module, source].
 */
function getFrameBrowserMarkedTerms(doc) {
    const termMaps = [];
    for (const { doc: frameDoc } of getFrames(doc)) {
        // The markers.js of the page in the frame, when translate mode runs there too.
        const loader = frameDoc?.defaultView?.odoo?.loader;
        const markers = loader?.modules.get("@test_translation_mode/core/markers");
        if (markers) {
            termMaps.push(markers.browserMarkedTerms);
        }
    }
    return termMaps;
}
