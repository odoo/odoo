/**
 * Find the terms in the page: the markers in its texts, attributes and input values,
 * in its iframes and on its canvases, and the unmarked texts worth looking up by their text
 * (see unmarked_texts.js).
 *
 * The page is left untouched, except for the texts drawn by the browser itself (tooltips,
 * the tab title, the options of native selects), which would show the markers as boxes.
 * Their markers are removed once read, and their terms remembered (see takeBrowserTextTermIds).
 */
import { canvasTexts, containsElement } from "./canvas_texts";
import { extractTermIds, MARKER_START, stripMarkers } from "../core/markers";
import { IGNORE_SELECTOR, isElementVisible } from "../core/page";
import { getUnmarkedId, isLookupCandidate, normalizeText } from "./unmarked_texts";

/**
 * @typedef {Element | import("./canvas_texts").CanvasText} TermElement
 * @typedef {{ element: TermElement, place: string }} TermOccurrence an element
 *  showing a term, and its place. The place is one of PLACE_NAMES, or the name
 *  of the attribute holding the term.
 * @typedef {Map<string, { text: string, doc: Document }>} UnmarkedTexts the
 *  unmarked texts worth looking up by their text, by id
 * @typedef {{ index: TermIndex, unmarked: UnmarkedTexts }} ScanResult what a
 *  scan of the page found
 * @typedef {ScanResult & { doc: Document, browserDrawnSelects: Map<Element, boolean> }} ScanContext
 *  what the scan of a document passes from node to node: the document, where
 *  to add what it finds, and the selects already checked
 */

// -----------------------------------------------------------------------------
// Places
// -----------------------------------------------------------------------------
// Where an element shows a term: in its text, in an attribute...

/** Attribute of the HTML field elements holding the markers of their whole value. */
export const FIELD_MARKERS_ATTRIBUTE = "data-translate-mode-markers";
/** The place of the terms of the tab title, which is not in the page. */
const TAB_TITLE = "tab-title";
/** The places other than attributes, and how the panel names them. */
const PLACE_NAMES = {
    text: "Text",
    value: "Value",
    // The options of a select drawn by the browser.
    option: "Option",
    canvas: "Drawn text",
    // The title of the browser tab. The term is held by the root element.
    [TAB_TITLE]: "Tab title",
    // HTML fields translated as a whole.
    [FIELD_MARKERS_ATTRIBUTE]: "HTML field",
};
/**
 * The attributes whose terms hover cards show: the texts the user sees,
 * or that assistive technologies read. Terms in other attributes, e.g. the `string`
 * of the containers of settings apps, are listed in the panel only.
 * Their hover card would show up when hovering any empty area of those containers.
 */
const ATTRIBUTES_SHOWN_ON_HOVER = new Set([
    "placeholder",
    // Placeholder of HTML fields.
    "o-we-hint-text",
    "title",
    "alt",
    "aria-label",
    "data-tooltip",
    "data-tooltip-info",
    "label",
]);

/**
 * @param {string} place see TermOccurrence
 * @returns {{ name: string, isAttribute: boolean, onHover: boolean }} the
 *  place, named after the attribute holding the term if it is one. onHover
 *  tells whether hovering the element shows the term in a hover card.
 */
export function describePlace(place) {
    if (place in PLACE_NAMES) {
        // The tab title is not in the page, so there is nothing to hover.
        return { name: PLACE_NAMES[place], isAttribute: false, onHover: place !== TAB_TITLE };
    }
    return { name: place, isAttribute: true, onHover: ATTRIBUTES_SHOWN_ON_HOVER.has(place) };
}

// -----------------------------------------------------------------------------
// Index
// -----------------------------------------------------------------------------

/**
 * The terms found by a scan, and their occurrences.
 */
export class TermIndex {
    /** @type {Map<string, TermOccurrence[]>} term id -> its occurrences */
    occurrences = new Map();
    /** @type {Map<TermElement, string[]>} element -> ids of the terms it holds */
    elementIds = new Map();

    /**
     * @param {string[]} ids
     * @param {TermElement} el
     * @param {string} place
     */
    add(ids, el, place) {
        for (const id of ids) {
            if (!this.occurrences.has(id)) {
                this.occurrences.set(id, []);
            }
            this.occurrences.get(id).push({ element: el, place });
        }
    }

    /**
     * Index the terms by element, once all are added.
     * The ids of an element are in the order the terms were first found in the page.
     * That is the order of the items of its hover card.
     * The tab title is not in the page, so it is left out.
     */
    indexElements() {
        for (const [id, occurrences] of this.occurrences) {
            for (const { element: el, place } of occurrences) {
                if (place === TAB_TITLE) {
                    continue;
                }
                const ids = this.elementIds.get(el) || [];
                if (!ids.includes(id)) {
                    ids.push(id);
                }
                this.elementIds.set(el, ids);
            }
        }
    }

    /**
     * @param {TermElement} el
     * @param {(place: string) => boolean} isWanted e.g. shown on hover
     * @returns {string[]} the ids of the terms el holds in a wanted place
     */
    getIdsInPlaces(el, isWanted) {
        return (this.elementIds.get(el) || []).filter((id) =>
            this.occurrences
                .get(id)
                ?.some((occurrence) => occurrence.element === el && isWanted(occurrence.place))
        );
    }

    /**
     * @param {string} id
     * @param {Element} [root] only the occurrences in root or its descendants
     * @returns {string[]} where the term is shown (see TermOccurrence), without duplicates
     */
    getPlaces(id, root = null) {
        const occurrences = (this.occurrences.get(id) || []).filter(
            ({ element }) => !root || element === root || containsElement(root, element)
        );
        return [...new Set(occurrences.map(({ place }) => place))];
    }

    /**
     * @param {string} id
     * @returns {TermOccurrence[]} the occurrences of a term that can be seen in the page now
     */
    getVisibleOccurrences(id) {
        return (this.occurrences.get(id) || []).filter(
            ({ element, place }) => place !== TAB_TITLE && isElementVisible(element)
        );
    }

    /**
     * @param {string} id
     * @returns {boolean} whether a term can be seen now, in the page or as the
     *  tab title
     */
    isVisible(id) {
        return (this.occurrences.get(id) || []).some(
            ({ element, place }) => place === TAB_TITLE || isElementVisible(element)
        );
    }
}

// -----------------------------------------------------------------------------
// Scanning
// -----------------------------------------------------------------------------

/**
 * Find the terms of the page, its iframes and its canvases.
 *
 * @returns {ScanResult}
 */
export function scanPage() {
    const index = new TermIndex();
    const unmarked = new Map();
    scanDocument(document, index, unmarked);
    for (const texts of canvasTexts.values()) {
        for (const text of texts) {
            index.add(text.ids, text, "canvas");
        }
    }
    index.indexElements();
    return { index, unmarked };
}

/**
 * Find the terms of a document: its tab title, and its nodes except those of translate mode.
 *
 * @param {Document} doc
 * @param {TermIndex} index
 * @param {UnmarkedTexts} unmarked
 */
function scanDocument(doc, index, unmarked) {
    if (!doc.body) {
        return;
    }
    /** @type {ScanContext} */
    const context = { doc, index, unmarked, browserDrawnSelects: new Map() };
    index.add(takeTabTitleTermIds(doc), doc.documentElement, TAB_TITLE);
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
        // Rejected elements are skipped with their subtree.
        acceptNode: (node) =>
            node.nodeType === Node.ELEMENT_NODE && node.matches(IGNORE_SELECTOR)
                ? NodeFilter.FILTER_REJECT
                : NodeFilter.FILTER_ACCEPT,
    });
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.nodeType === Node.TEXT_NODE) {
            scanTextNode(node, context);
        } else {
            scanElement(node, context);
        }
    }
}

/**
 * Find the terms of a text: marked, in an option drawn by the browser, or unmarked.
 *
 * @param {Text} node
 * @param {ScanContext} context
 */
function scanTextNode(node, { doc, index, unmarked, browserDrawnSelects }) {
    // This is always an element, because the walk starts at the body.
    const parent = node.parentElement;
    const option = parent.closest("option");
    if (option && isBrowserDrawnOption(option, browserDrawnSelects)) {
        // The option is drawn by the browser, so the term is shown by the select.
        index.add(takeBrowserOptionTermIds(node), option.closest("select") || option, "option");
    } else if (node.nodeValue.includes(MARKER_START)) {
        index.add(extractTermIds(node.nodeValue), parent, "text");
    } else if (!option) {
        addUnmarkedText(node, parent, { doc, index, unmarked });
    }
}

/**
 * Add an unmarked text, to look up by its text if it may come from a term.
 *
 * @param {Text} node
 * @param {Element} parent
 * @param {ScanContext} context
 */
function addUnmarkedText(node, parent, { doc, index, unmarked }) {
    const text = normalizeText(node.nodeValue);
    if (text && isLookupCandidate(text, parent)) {
        const id = getUnmarkedId(text);
        unmarked.set(id, { text, doc: unmarked.get(id)?.doc || doc });
        index.add([id], parent, "text");
    }
}

/**
 * Find the terms of an element: in its attributes, its value, and the document of an iframe.
 *
 * @param {Element} el
 * @param {ScanContext} context
 */
function scanElement(el, { index, unmarked }) {
    for (const attr of el.attributes) {
        if (isBrowserDrawnAttribute(el, attr.name)) {
            index.add(takeBrowserAttributeTermIds(el, attr.name), el, attr.name);
        } else if (attr.value.includes(MARKER_START)) {
            index.add(extractTermIds(attr.value), el, attr.name);
        }
    }
    // The value of a field is a property, not an attribute.
    if ((el.tagName === "INPUT" || el.tagName === "TEXTAREA") && el.value?.includes(MARKER_START)) {
        index.add(extractTermIds(el.value), el, "value");
    }
    if (el.tagName === "IFRAME") {
        const iframeDoc = el.contentDocument;
        if (iframeDoc) {
            scanDocument(iframeDoc, index, unmarked);
        }
    }
}

// -----------------------------------------------------------------------------
// Browser texts
// -----------------------------------------------------------------------------
// The texts drawn by the browser itself, which would show the markers as boxes.

/**
 * The browser texts whose markers were removed.
 * For each owner (an element, a text node, a document), it holds the ids read in each of its texts.
 *
 * @type {WeakMap<object, Map<string, { value: string, ids: string[] }>>}
 */
const browserTextTermIds = new WeakMap();

/**
 * Remove the markers of the browser texts that mutations changed.
 * This is done right away (mutation observers run before the page is painted),
 * rather than at the next scan. Otherwise, tooltips and options would show the markers
 * as boxes meanwhile. Their terms are remembered (see `takeBrowserTextTermIds`).
 * The tab title of each changed document is stripped too.
 *
 * @param {MutationRecord[]} mutations
 */
export function stripBrowserTexts(mutations) {
    const docs = new Set();
    for (const mutation of mutations) {
        const { target } = mutation;
        docs.add(target.ownerDocument || target);
        if (mutation.type === "attributes") {
            stripBrowserAttribute(target, mutation.attributeName);
        } else if (mutation.type === "characterData") {
            stripBrowserOptionText(target);
        } else {
            mutation.addedNodes.forEach(stripBrowserTextsInTree);
        }
    }
    for (const doc of docs) {
        takeTabTitleTermIds(doc);
    }
}

/**
 * Strip an attribute, when the browser draws it.
 *
 * @param {Element} el
 * @param {string} name the name of an attribute of el
 */
function stripBrowserAttribute(el, name) {
    const value = el.getAttribute(name);
    if (value?.includes(MARKER_START) && isBrowserDrawnAttribute(el, name)) {
        takeBrowserAttributeTermIds(el, name);
    }
}

/**
 * Strip a text, when it is in an option drawn by the browser.
 *
 * @param {Text} node
 */
function stripBrowserOptionText(node) {
    const option = node.parentElement?.closest("option");
    if (node.nodeValue.includes(MARKER_START) && option && isBrowserDrawnOption(option)) {
        takeBrowserOptionTermIds(node);
    }
}

/**
 * Strip the browser texts of a node added to the page, and of its descendants.
 *
 * @param {Node} root
 */
function stripBrowserTextsInTree(root) {
    if (root.nodeType === Node.TEXT_NODE) {
        stripBrowserOptionText(root);
    } else if (root.nodeType === Node.ELEMENT_NODE) {
        for (const el of [root, ...root.querySelectorAll("[title], option, optgroup")]) {
            stripBrowserAttribute(el, "title");
            stripBrowserAttribute(el, "label");
            if (el.tagName === "OPTION") {
                const walker = el.ownerDocument.createTreeWalker(el, NodeFilter.SHOW_TEXT);
                for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                    stripBrowserOptionText(node);
                }
            }
        }
    }
}

/**
 * @param {Document} doc
 * @returns {string[]} the ids of the terms of the tab title, see takeBrowserTextTermIds
 */
function takeTabTitleTermIds(doc) {
    return takeBrowserTextTermIds(doc, "title", doc.title, (value) => (doc.title = value));
}

/**
 * @param {Element} el
 * @param {string} name an attribute drawn by the browser, see isBrowserDrawnAttribute
 * @returns {string[]} the ids of its terms, see takeBrowserTextTermIds
 */
function takeBrowserAttributeTermIds(el, name) {
    return takeBrowserTextTermIds(el, name, el.getAttribute(name), (value) =>
        el.setAttribute(name, value)
    );
}

/**
 * @param {Text} node the text of an option drawn by the browser
 * @returns {string[]} the ids of its terms, see takeBrowserTextTermIds
 */
function takeBrowserOptionTermIds(node) {
    return takeBrowserTextTermIds(
        node,
        "text",
        node.nodeValue,
        (value) => (node.nodeValue = value)
    );
}

/**
 * Return the ids of the terms marked in a browser text, removing its markers.
 *
 * @param {object} owner object holding the text (element, text node, document)
 * @param {string} key which text of the owner
 * @param {string} value current text
 * @param {(value: string) => void} setValue
 */
function takeBrowserTextTermIds(owner, key, value, setValue) {
    let texts = browserTextTermIds.get(owner);
    if (value.includes(MARKER_START)) {
        const ids = extractTermIds(value);
        const stripped = stripMarkers(value);
        if (!texts) {
            texts = new Map();
            browserTextTermIds.set(owner, texts);
        }
        texts.set(key, { value: stripped, ids });
        // The change is observed again by the mutation observer,
        // but the value no longer has markers.
        setValue(stripped);
        return ids;
    }
    // The text was already stripped by a previous scan, unless it was changed since.
    const memory = texts?.get(key);
    return memory && memory.value === value ? memory.ids : [];
}

/**
 * Whether the texts of an option are browser texts.
 * They are, unless its select is customizable (appearance: base-select). Then the page draws them.
 *
 * @param {Element} option
 * @param {Map<Element, boolean>} [cache] by select, while scanning
 */
function isBrowserDrawnOption(option, cache) {
    const select = option.closest("select");
    if (!select) {
        // An option of a datalist, shown by the browser as suggestions.
        return true;
    }
    if (cache?.has(select)) {
        return cache.get(select);
    }
    const drawnByBrowser =
        select.ownerDocument.defaultView.getComputedStyle(select).appearance !== "base-select";
    cache?.set(select, drawnByBrowser);
    return drawnByBrowser;
}

/**
 * Whether an attribute is drawn by the browser: a tooltip (title), or the label of an option.
 *
 * @param {Element} el
 * @param {string} name
 */
function isBrowserDrawnAttribute(el, name) {
    return name === "title" || (name === "label" && /^(OPTION|OPTGROUP)$/.test(el.tagName));
}
