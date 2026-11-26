import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { loadBundle } from "@web/core/assets";

const HIGHLIGHT_UTILS_MODULE = "@website/js/highlight_utils";
let highlightUtils;

/**
 * The highlight utils are only needed on pages with a text highlight: they
 * are not part of the frontend bundle, load them on demand.
 */
async function loadHighlightUtils() {
    if (!odoo.loader.modules.has(HIGHLIGHT_UTILS_MODULE)) {
        await loadBundle("website.assets_text_highlight");
    }
    highlightUtils = odoo.loader.modules.get(HIGHLIGHT_UTILS_MODULE);
}

export class TextHighlight extends Interaction {
    static selector = "#wrapwrap";
    dynamicContent = {
        _root: {
            "t-on-text_highlight_added": ({ target }) => this.onTextHighlightAdded(target),
        },
    };

    setup() {
        this.observerLock = new Map();
        this.observed = new WeakSet();
        this.resizeObserver = new window.ResizeObserver(this.updateEntries.bind(this));
        this.mutationObserver = new window.MutationObserver(this.updateEntries.bind(this));
    }

    async willStart() {
        if (this.el.querySelector(".o_text_highlight")) {
            await loadHighlightUtils();
        }
    }

    start() {
        for (const textEl of this.el.querySelectorAll(".o_text_highlight")) {
            this.handleEl(textEl);
        }
    }

    destroy() {
        this.resizeObserver.disconnect();
        this.mutationObserver.disconnect();
    }

    updateEntries(entries) {
        this.waitForAnimationFrame(() => this._updateEntries(entries));
    }
    _updateEntries(entries) {
        const closestToObserves = new Set();
        for (const { target, addedNodes = [], removedNodes = [] } of entries) {
            const elements = [target, ...addedNodes, ...removedNodes]
                .map((el) => (el.nodeType === Node.ELEMENT_NODE ? el : el.parentElement))
                .filter(Boolean);
            if (!elements.length) {
                continue;
            }
            const hasSvg = elements.some((el) => el.closest(".o_text_highlight_svg"));
            if (hasSvg) {
                continue;
            }
            closestToObserves.add(highlightUtils.closestToObserve(target, this.el));
        }
        for (const closestToObserve of closestToObserves) {
            const highlightEls = [...closestToObserve.querySelectorAll(".o_text_highlight")];
            const highlightEl = closestToObserve.closest(".o_text_highlight");
            if (highlightEl) {
                highlightEls.unshift(highlightEl);
            }
            for (const el of highlightEls) {
                const highlightID = highlightUtils.getCurrentTextHighlight(el);
                const currentSVGs = el.querySelectorAll(".o_text_highlight_svg");
                for (const svg of currentSVGs) {
                    svg.remove();
                }
                const svgs = highlightUtils.makeHighlightSvgs(el, highlightID);

                for (const svg of svgs.toReversed()) {
                    this.insert(svg, el, "afterbegin");
                    highlightUtils.adaptHighlightPosition(el, svg);
                }
            }
        }
    }

    /**
     * @param {HTMLElement} el
     */
    handleEl(el) {
        this.observed.add(el);
        // The `ResizeObserver` cannot detect the width change on highlight
        // units (`.o_text_highlight_item`) as long as the width of the entire
        // `.o_text_highlight` element remains the same, so we need to observe
        // each one of them and do the adjustment only once for the whole text.
        for (const elToObserve of highlightUtils.getObservedEls(el)) {
            this.resizeObserver.observe(elToObserve);
        }
        const closestToObserveEl = highlightUtils.closestToObserve(el, this.el);
        this.mutationObserver.observe(closestToObserveEl, {
            childList: true,
            characterData: true,
            subtree: true,
        });
        this.mutationObserver.observe(el, {
            attributes: true,
        });
        this.updateEntries([{ target: el }]);
    }

    /**
     * @param {HTMLElement} el
     */
    async onTextHighlightAdded(el) {
        // todo: what was the purpose of this?
        // this.lockTextHighlightObserver(el);
        await this.waitFor(loadHighlightUtils());
        this.handleEl(el);
    }
}

registry.category("public.interactions").add("website.text_highlight", TextHighlight);

registry.category("public.interactions.edit").add("website.text_highlight", {
    Interaction: TextHighlight,
});
