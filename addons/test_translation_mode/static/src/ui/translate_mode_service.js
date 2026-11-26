/**
 * The translate mode service. It connects the parts of translate mode in the browser:
 * it scans the page when it changes, has the terms found resolved,
 * and holds the state shown by the panel and the hover cards.
 *
 * The service writes its state, except two keys.
 * They are written by the helpers that update them later, on their own (after a timer,
 * or when the server answers):
 * - `state.terms`, by TermResolver (resolve.js);
 * - `state.hoverCard`, by HoverCards (hover_cards.js).
 *
 * The map of the files is in README.md, at the root of the module.
 */
import { reactive } from "@web/owl2/utils";
import { registry } from "@web/core/registry";
import { shallowEqual } from "@web/core/utils/objects";
import { debounce } from "@web/core/utils/timing";
import { canvasTextListeners } from "../scan/canvas_texts";
import { copyWithoutMarkers, patchClipboard } from "./clipboard";
import { drawOutlines } from "./outlines/outlines";
import { HoverCards } from "./hover_card/hover_cards";
import { translateMode } from "../core/mode";
import { applyLayout } from "./layout";
import { getFrames, IGNORE_SELECTOR, scrollToElement } from "../core/page";
import { loadPreference, savePreference } from "./preferences";
import { TermResolver } from "../resolve/resolve";
import { scanPage, stripBrowserTexts, TermIndex } from "../scan/scan";
import { TranslateModeHoverCard } from "./hover_card/hover_card";
import { showLayersOnTop } from "./top_layer";
import { TranslateModePanel } from "./panel/panel";

const SCAN_DELAY = 250;
/** What the mutation observer watches, in the page and its iframes. */
const OBSERVED_CHANGES = {
    attributes: true,
    characterData: true,
    childList: true,
    subtree: true,
};

class TranslateModeService {
    /** The terms found by the last scan. */
    index = new TermIndex();
    /** @type {number | null} when the term was selected, for the pulse */
    pulseStart = null;
    state = reactive({
        /** @type {string[]} ids of the terms currently in the page */
        pageTermIds: [],
        /** @type {Record<string, import("../resolve/resolve").ResolvedTerm>} */
        terms: {},
        /** @type {string | null} */
        selectedTermId: null,
        panelOpen: loadPreference("panelOpen"),
        hoverCardsEnabled: loadPreference("hoverCards"),
        /** Whether every text needing attention is outlined. */
        outlineAll: loadPreference("outlineAll"),
        /** What the shown hover card is about, see getHoverCard in hover_cards.js. */
        hoverCard: null,
        /**
         * What the panel tells about the terms of the page, as it is now (see _updatePageSummary).
         * It holds where each term is shown, and the terms hidden.
         */
        pageSummary: {
            /** @type {Record<string, string[]>} */
            places: {},
            /** @type {Record<string, true>} */
            hidden: {},
        },
    });

    /**
     * @param {import("services").ServiceFactories} services
     */
    constructor({ ui }) {
        this.ui = ui;
        this.hoverCards = new HoverCards(this.state);
        this.resolver = new TermResolver(this.state.terms, {
            onUpdate: () => {
                if (this.state.outlineAll) {
                    this._drawOutlines();
                }
                this._updatePageSummary();
            },
            onRetry: () => this.scheduleScan(),
        });
        // Measuring every text of the page is costly. Wait until the page stops moving.
        this.schedulePageSummaryUpdate = debounce(() => this._updatePageSummary(), SCAN_DELAY);
        this.observer = new MutationObserver((mutations) => this._onMutations(mutations));
        this.scheduleScan = debounce(() => this.scan(), SCAN_DELAY);
        // On scroll and resize, the layers are not raised again.
        // It would stop the scrolling (e.g. the smooth scrolling of a long hover card).
        this.onPageMoved = debounce(() => {
            this._drawOutlines({ raise: false });
            this.hoverCards.update(this.index);
            this.schedulePageSummaryUpdate();
        }, "animationFrame");
        // Scrolling our own elements (a long hover card, the panel) moves nothing in the page.
        // So there is no work for each of its frames.
        this.onScroll = (ev) => {
            if (ev.target?.nodeType !== Node.ELEMENT_NODE || !ev.target.closest(IGNORE_SELECTOR)) {
                this.onPageMoved();
            }
        };
        this.onPointerMove = (ev) => {
            if (this.state.hoverCardsEnabled) {
                this.hoverCards.pointerMove(ev);
            }
        };
        this.onPointerDown = (ev) => this.hoverCards.pointerDown(ev);
        // After the size of the web client is updated for the window.
        this.onResize = debounce(() => this._applyLayout(), "animationFrame");
        /**
         * The iframes of the page already watched. They are kept here rather than on the iframes.
         * An attribute on them could be saved with the content holding them
         * (e.g. a page edited in the website editor).
         * It is a WeakSet, so the iframes removed from the page are not kept alive.
         *
         * @type {WeakSet<HTMLIFrameElement>}
         */
        this.watchedIframes = new WeakSet();
        // Created by start(), and undone by stop().
        /** @type {AbortController | null} removes the listeners added by start() */
        this.abortController = null;
        /** @type {(() => void) | null} */
        this.unpatchClipboard = null;
        this.outlineLayer = document.createElement("div");
        this.outlineLayer.dataset.translateModeIgnore = "";
        this.outlineLayer.className = "o_test_translation_mode_layer";
        this.outlineLayer.popover = "manual";
    }

    start() {
        document.body.append(this.outlineLayer);
        this.raiseLayers();
        this.observer.observe(document.body, OBSERVED_CHANGES);
        // The tab title, which is in the head.
        this.observer.observe(document.head, {
            characterData: true,
            childList: true,
            subtree: true,
        });
        // Removes every listener added with its signal, see stop().
        this.abortController = new AbortController();
        const { signal } = this.abortController;
        this._listen(window);
        window.addEventListener("resize", this.onPageMoved, { passive: true, signal });
        window.addEventListener("resize", this.onResize, { passive: true, signal });
        this._applyLayout();
        canvasTextListeners.add(this.scheduleScan);
        this.unpatchClipboard = patchClipboard();
        this.scheduleScan();
    }

    /**
     * Undo start(). Stop watching the page, and give it its room back. Used by the tests.
     */
    stop() {
        for (const debounced of [
            this.scheduleScan,
            this.schedulePageSummaryUpdate,
            this.onPageMoved,
            this.onResize,
        ]) {
            debounced.cancel();
        }
        this.observer.disconnect();
        this.resolver.stop();
        this.outlineLayer.remove();
        this.abortController.abort();
        this.watchedIframes = new WeakSet();
        canvasTextListeners.delete(this.scheduleScan);
        this.unpatchClipboard();
        this.hoverCards.hide();
        applyLayout(this.ui, false);
    }

    // Public

    /**
     * Find the terms of the page, and ask the server about the new ones.
     */
    scan() {
        const result = scanPage();
        const { index } = result;
        this.index = index;
        // Canvases are redrawn often. The list is only replaced when it changes,
        // so the panel is not rendered again for nothing.
        const ids = [...index.occurrences.keys()];
        if (!shallowEqual(ids, this.state.pageTermIds)) {
            this.state.pageTermIds = ids;
        }
        this.hoverCards.update(index);
        this._observeIframes();
        this.resolver.resolveScan(result);
        this._drawOutlines();
        this._updatePageSummary();
    }

    /**
     * Show the outlines and the hover card above everything in the page, see showLayersOnTop.
     */
    raiseLayers() {
        // Raising hides the layers for a moment.
        // The browser would then drop the scrolling under the pointer
        // (e.g. a long card scrolled with the mouse wheel would stop until the mouse moves).
        if (!this.hoverCards.pointerInCard) {
            showLayersOnTop();
        }
    }

    /**
     * Select a term (or none). Scroll to its first visible text,
     * outline it in the page with a pulse, and show it in the panel.
     *
     * @param {string | null} id
     */
    selectTerm(id) {
        const first = id && this.index.getVisibleOccurrences(id)[0];
        if (first) {
            scrollToElement(first.element);
        }
        this.state.selectedTermId = id;
        this.pulseStart = id ? performance.now() : null;
        this._drawOutlines();
    }

    /**
     * @param {boolean} open
     */
    setPanelOpen(open) {
        this.state.panelOpen = open;
        savePreference("panelOpen", open);
        if (!open) {
            this.selectTerm(null);
        }
        this._applyLayout();
    }

    /**
     * @param {boolean} enabled
     */
    setOutlineAll(enabled) {
        this.state.outlineAll = enabled;
        savePreference("outlineAll", enabled);
        this._drawOutlines();
    }

    /**
     * @param {boolean} enabled
     */
    setHoverCardsEnabled(enabled) {
        this.state.hoverCardsEnabled = enabled;
        savePreference("hoverCards", enabled);
        if (!enabled) {
            this.hoverCards.hide();
        }
    }

    // Scanning

    /**
     * @param {MutationRecord[]} mutations
     */
    _onMutations(mutations) {
        // Our own elements (the outlines redrawn on scroll, the panel...) change often,
        // and hold no text of the page.
        const relevant = mutations.filter((mutation) => {
            const el =
                mutation.target.nodeType === Node.ELEMENT_NODE
                    ? mutation.target
                    : mutation.target.parentElement;
            return !el?.closest(IGNORE_SELECTOR);
        });
        if (relevant.length) {
            stripBrowserTexts(relevant);
            this.scheduleScan();
        }
    }

    /**
     * Watch the iframes of the page like the page itself.
     */
    _observeIframes() {
        for (const { iframe, doc } of getFrames(document)) {
            const body = doc?.body;
            if (body) {
                this.observer.observe(body, OBSERVED_CHANGES);
            }
            if (!this.watchedIframes.has(iframe)) {
                this.watchedIframes.add(iframe);
                const onLoad = () => {
                    this._listenIframe(iframe);
                    this.scheduleScan();
                };
                iframe.addEventListener("load", onLoad, { signal: this.abortController.signal });
                this._listenIframe(iframe);
            }
        }
    }

    // Page summary

    /**
     * Update what the panel tells about the terms of the page (state.pageSummary),
     * only when it changed. The panel is rendered again for each change.
     */
    _updatePageSummary() {
        const places = {};
        const hidden = {};
        for (const id of this.index.occurrences.keys()) {
            places[id] = this.index.getPlaces(id);
            if (!this.index.isVisible(id)) {
                hidden[id] = true;
            }
        }
        const page = { places, hidden };
        if (JSON.stringify(page) !== JSON.stringify(this.state.pageSummary)) {
            this.state.pageSummary = page;
        }
    }

    // Outlines

    /**
     * @param {{ raise?: boolean }} [options] raise is whether to show the
     *  layers above what was shown in the meantime, see raiseLayers
     */
    _drawOutlines({ raise = true } = {}) {
        drawOutlines(this.outlineLayer, {
            index: this.index,
            terms: this.state.terms,
            outlineAll: this.state.outlineAll,
            selectedTermId: this.state.selectedTermId,
            pulseStart: this.pulseStart,
        });
        if (raise && this.outlineLayer.childElementCount) {
            this.raiseLayers();
        }
    }

    // Layout

    _applyLayout() {
        applyLayout(this.ui, this.state.panelOpen);
        this.onPageMoved();
    }

    // Listeners

    /**
     * Listen to a window, i.e. the page or one of its iframes.
     * Listening to it again (e.g. when its iframe loads) adds nothing.
     * The browser ignores a listener already added.
     *
     * @param {Window} win
     */
    _listen(win) {
        const { signal } = this.abortController;
        const options = { capture: true, passive: true, signal };
        win.addEventListener("pointermove", this.onPointerMove, options);
        win.addEventListener("scroll", this.onScroll, options);
        win.addEventListener("pointerdown", this.onPointerDown, options);
        // It runs last, after the handlers of the page (e.g. the HTML editor's).
        win.addEventListener("copy", copyWithoutMarkers, { signal });
        win.addEventListener("cut", copyWithoutMarkers, { signal });
    }

    /**
     * @param {HTMLIFrameElement} iframe
     */
    _listenIframe(iframe) {
        const win = iframe.contentDocument?.defaultView;
        if (win) {
            this._listen(win);
        }
    }
}

export const translateModeService = {
    // The loader tells whether the page is in translate mode.
    dependencies: ["translate_mode_loader", "ui"],
    start(env, services) {
        if (!translateMode.active) {
            return null;
        }
        const service = new TranslateModeService(services);
        service.start();
        registry.category("main_components").add("translate-mode-panel", {
            Component: TranslateModePanel,
            props: {},
        });
        registry.category("main_components").add("translate-mode-hover-card", {
            Component: TranslateModeHoverCard,
            props: {},
        });
        return service;
    },
};

registry.category("services").add("translate_mode", translateModeService);
