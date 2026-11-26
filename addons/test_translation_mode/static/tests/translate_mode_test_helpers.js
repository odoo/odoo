/**
 * Helpers to test translate mode as it runs in a page.
 * They use the real service, its panel and its hover card, with the answers of the server mocked.
 */
import { advanceTime, after, animationFrame, getFixture, runAllTimers } from "@odoo/hoot";
import { freezeTime } from "@odoo/hoot-dom";
import { setElementContent } from "@web/core/utils/html";
import { makeMockEnv, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { makeTermId, makeMarker } from "@test_translation_mode/core/markers";
import { translateMode } from "@test_translation_mode/core/mode";
import { uninstallCanvasCapture } from "@test_translation_mode/scan/canvas_texts";
import { stopCollectingServerStrings } from "@test_translation_mode/scan/unmarked_texts";
import { HOVER_CARD_SELECTOR } from "@test_translation_mode/ui/hover_card/hover_card";
import { LEAVE_DELAY } from "@test_translation_mode/ui/hover_card/hover_cards";

/**
 * A term as resolved by the server.
 *
 * @param {string} module
 * @param {string} source
 * @param {string} translation
 * @param {string} [state]
 */
export function resolvedTerm(
    module,
    source,
    translation,
    state = translation ? "translated" : "untranslated"
) {
    return {
        module,
        source,
        translation,
        state,
        link: `https://weblate.test/${module}/${makeTermId(module, source)}`,
    };
}

/**
 * A text marked with its term, as sent by the server in translate mode.
 *
 * @param {{ module: string, source: string, translation: string }} term
 */
export function markedText({ module, source, translation }) {
    return makeMarker(module, source) + (translation || source);
}

/**
 * Start translate mode in the page given as HTML, as in a page opened with ?debug=translate.
 *
 * @param {import("@odoo/owl").Markup | ""} html the page, in the fixture
 * @param {object} [server] what the server answers
 * @param {ReturnType<typeof resolvedTerm>[]} [server.terms] the terms it knows
 * @param {Record<string, ReturnType<typeof resolvedTerm>>} [server.texts] the
 *  terms of unmarked texts, by text
 * @returns {Promise<object>} the translate mode service, once the page is
 *  scanned and its terms resolved. The time is then frozen: the timers of the
 *  service (scans, hover cards...) only fire when the test advances the time,
 *  e.g. with rescan or hoverAt.
 */
export async function startTranslateMode(html, { terms = [], texts = {} } = {}) {
    const termsById = Object.fromEntries(
        terms.map((term) => [makeTermId(term.module, term.source), term])
    );
    onRpc("/test_translation_mode/resolve_terms", async (request) => {
        const { params } = await request.json();
        // Like the server, ignore what it knows nothing about, e.g. the texts of the web client
        // translated by _t in the tests.
        const ignored = { module: "", source: "", translation: "", state: "ignored", link: false };
        return Object.fromEntries(params.term_ids.map((id) => [id, termsById[id] || ignored]));
    });
    onRpc("/test_translation_mode/resolve_texts", async (request) => {
        const { params } = await request.json();
        return Object.fromEntries(
            params.texts.filter((text) => texts[text]).map((text) => [text, texts[text]])
        );
    });
    setElementContent(getFixture(), html);
    const env = await makeMockEnv({ debug: "translate" });
    const service = env.services.translate_mode;
    after(() => {
        service.stop();
        uninstallCanvasCapture();
        stopCollectingServerStrings();
        translateMode.active = false;
    });
    await mountWithCleanup(MainComponentsContainer);
    await rescan(service);
    freezeTime();
    return service;
}

/**
 * Scan the page now, and wait for its terms to be resolved and shown.
 *
 * @param {object} service
 */
export async function rescan(service) {
    // Wait for what changed to be rendered, e.g. a notification just added.
    await animationFrame();
    service.scan();
    await runAllTimers();
    await animationFrame();
}

/**
 * Rest the pointer on an element, and wait for the hover card to change.
 *
 * @param {Element} el
 * @param {{ x?: number, y?: number }} [point] in the viewport, by default the
 *  center of the element
 */
export async function hoverAt(el, { x, y } = {}) {
    const rect = el.getBoundingClientRect();
    el.dispatchEvent(
        new PointerEvent("pointermove", {
            bubbles: true,
            pointerType: "mouse",
            clientX: x ?? rect.left + rect.width / 2,
            clientY: y ?? rect.top + rect.height / 2,
        })
    );
    // The longer of the two delays, for when another card is shown.
    await advanceTime(LEAVE_DELAY);
    await animationFrame();
}

/** @returns {HTMLElement | null} the row of the selected term, in the panel */
export function getActiveRow() {
    return document.querySelector(
        ".o_test_translation_mode_panel .o_test_translation_mode_term_row.o_test_translation_mode_active"
    );
}

/** @returns {HTMLElement | null} the hover card shown */
export function getHoverCard() {
    return document.querySelector(HOVER_CARD_SELECTOR);
}

/**
 * A translated term shows its source under its translation.
 * An untranslated one only shows its source.
 *
 * @returns {string[]} the sources of the terms of the hover card
 */
export function getHoverCardSources() {
    return [...document.querySelectorAll(`${HOVER_CARD_SELECTOR} li`)].map(
        (li) =>
            (
                li.querySelector(".o_test_translation_mode_source") ||
                li.querySelector(".o_test_translation_mode_shown")
            ).textContent
    );
}

/**
 * @param {HTMLElement} el e.g. the hover card
 * @returns {boolean} whether el is the element drawn at its center, which
 *  means it is above everything else
 */
export function isOnTop(el) {
    const rect = el.getBoundingClientRect();
    return el.contains(
        document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
    );
}
