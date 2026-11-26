/**
 * How the panel and the hover cards show a term.
 * This covers its text, its state, where it is shown and how it was found.
 */
import { describePlace } from "../scan/scan";
import { normalizeText } from "../scan/unmarked_texts";

/** States by priority. What needs attention comes first. */
const STATE_PRIORITY = ["untranslated", "unknown", "pending", "translated"];

/**
 * @param {import("../resolve/resolve").ResolvedTerm | undefined} term
 * @returns {string} its state, "pending" while not resolved
 */
export function getTermState(term) {
    return term?.state || "pending";
}

/**
 * @param {Iterable<string>} states
 * @returns {string | undefined} the state needing the most attention among
 *  them (see STATE_PRIORITY)
 */
export function getMostUrgentState(states) {
    const present = new Set(states);
    return STATE_PRIORITY.find((state) => present.has(state));
}

/**
 * @param {import("../resolve/resolve").ResolvedTerm | undefined} term
 * @returns {boolean} whether the term is listed, i.e. not ignored as data (see TermResolver)
 */
export function isListedTerm(term) {
    return term?.state !== "ignored";
}

/**
 * Attributes holding translatable texts. They are TRANSLATED_ATTRS in translate.py,
 * without their QWeb versions (checked by test_display_text_attributes).
 * The most common come first, since this is the order their texts are shown in.
 */
const TEXT_ATTRIBUTES = [
    "title",
    "alt",
    "placeholder",
    "aria-label",
    "data-tooltip",
    "label",
    "string",
    "help",
    "add-label",
    "aria-keyshortcuts",
    "aria-placeholder",
    "aria-roledescription",
    "aria-valuetext",
    "avg",
    "cancel-label",
    "confirm",
    "confirm-label",
    "confirm-title",
    "sum",
    "value_label",
];

/**
 * Readable version of a term for the panel and the hover card.
 * Terms of view archs and HTML fields may contain markup, e.g. "Click <b>here</b>"
 * or '<span class="fa fa-building-o" title="Values set here..."/>'.
 * Show their text, or the text of their attributes when they have none.
 *
 * @param {string} text
 * @returns {string}
 */
export function displayText(text) {
    if (!text || !text.includes("<")) {
        return text;
    }
    // Cached, as it is shown on each render of the panel and the hover cards.
    if (!readableTexts.has(text)) {
        if (readableTexts.size >= MAX_READABLE_TEXTS) {
            readableTexts.delete(readableTexts.keys().next().value);
        }
        readableTexts.set(text, parseDisplayText(text));
    }
    return readableTexts.get(text);
}

/** The most texts kept in readableTexts. The oldest are forgotten first. */
const MAX_READABLE_TEXTS = 2000;
/** @type {Map<string, string>} term with markup -> its readable text */
const readableTexts = new Map();

/**
 * Elements that start a new line. Their texts are words of their own, but textContent joins them
 * (e.g. "Line one<br>Line two"). Inline elements don't: a word can span them (e.g. "un<b>believ</b>able").
 */
const LINE_BREAKING_ELEMENTS = [
    "address",
    "article",
    "aside",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
].join(",");

/**
 * @param {string} text with markup
 */
function parseDisplayText(text) {
    // Parsed as an inert document, so nothing is loaded or executed.
    const doc = new DOMParser().parseFromString(`<div>${text}</div>`, "text/html");
    const root = doc.body.firstElementChild;
    for (const el of root.querySelectorAll(LINE_BREAKING_ELEMENTS)) {
        el.before(" ");
        el.after(" ");
    }
    const content = normalizeText(root.textContent);
    if (content) {
        return content;
    }
    const attributes = [...root.querySelectorAll("*")].flatMap((el) =>
        TEXT_ATTRIBUTES.map((name) => el.getAttribute(name)).filter(Boolean)
    );
    return attributes.join(" / ") || text;
}

/**
 * @param {{ alternatives?: number }} term found by its text
 */
function formatFoundByText(term) {
    const others = term.alternatives || 0;
    if (!others) {
        return "found by its text";
    }
    return `found by its text (${others} other possible term${others > 1 ? "s" : ""})`;
}

/**
 * @param {Iterable<string>} places where the term is shown, see TermOccurrence
 * @param {{ foundByText?: boolean } | undefined} term
 * @returns {{ places: { name: string, isAttribute: boolean }[], note: string }}
 *  the details worth telling about a term, besides its module. They are where
 *  it is shown, unless only as a text (the usual case), and how it was found.
 */
export function formatDetails(places, term) {
    const described = new Map();
    for (const place of places) {
        if (place !== "text") {
            const { name, isAttribute } = describePlace(place);
            described.set(place, { name, isAttribute });
        }
    }
    const note = (term?.foundByText && formatFoundByText(term)) || "";
    return { places: [...described.values()], note };
}
