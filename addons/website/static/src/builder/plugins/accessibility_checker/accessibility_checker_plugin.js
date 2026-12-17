import { Plugin, shared } from "@html_editor/plugin";
import { signal } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { convertCSSColorToRgba } from "@web/core/utils/colors";
import { debounce, throttleForAnimation } from "@web/core/utils/timing";
import { increaseContrast, measureTextContrasts } from "../theme/contrast";
import { checkContrasts, isSameColor } from "../theme/contrast_checks";
import { ContrastFixPopover } from "../theme/contrast_fix_popover";
import { AccessibilityCheckerDialog } from "./accessibility_checker_dialog";

const HEADING_SELECTOR = "h1, h2, h3, h4, h5, h6";

/**
 * @param {HTMLElement} el
 * @param {string} property
 * @returns {number[] | null} the [r, g, b] color of the CSS `property` of
 *   `el`, or null if it is not opaque
 */
function getOpaqueColor(el, property) {
    const rgba = convertCSSColorToRgba(el.ownerDocument.defaultView.getComputedStyle(el)[property]);
    return rgba?.opacity === 100 ? [rgba.red, rgba.green, rgba.blue] : null;
}

/**
 * Infer the theme colors that the text of a page element uses, from its color
 * preset and the kind of element. A color is only assumed to come from the
 * theme when it has the value of the theme color: a color customized on the
 * element, or by the snippet, has no theme color to fix.
 *
 * @param {HTMLElement} el
 * @param {(variable: string) => number[] | null} getColor
 * @returns {import("../theme/contrast_checks").ContrastTarget}
 */
function getPageTarget(el, getColor) {
    // Outside of any color preset, the page has the colors of the first one.
    const presetEl = el.closest(".o_cc");
    const preset = presetEl?.className.match(/\bo_cc(\d)\b/)?.[1] || "1";
    const presetVariable = (key) => `o-cc${preset}-${key}`;
    const closestInPreset = (fromEl, selector) => {
        const closestEl = fromEl.closest(selector);
        return closestEl && (!presetEl || presetEl.contains(closestEl)) ? closestEl : null;
    };
    const ifColorOf = (variable, colorEl, property = "color") =>
        isSameColor(getColor(variable), getOpaqueColor(colorEl, property)) ? variable : undefined;
    const backgroundVariable = presetVariable("bg");

    const buttonEl = closestInPreset(el, ".btn");
    if (buttonEl) {
        const type = ["primary", "secondary"].find((type) =>
            buttonEl.matches(`.btn-${type}, .btn-outline-${type}`)
        );
        const variable = type && presetVariable(`btn-${type}`);
        if (!variable) {
            return {};
        }
        // The text color of buttons is computed from their background color.
        if (buttonEl.matches(`.btn-${type}`)) {
            return { variable: ifColorOf(variable, buttonEl, "backgroundColor"), role: "button" };
        }
        // Outline buttons can be adjusted to differ from the background.
        const color = getOpaqueColor(el, "color");
        const isThemeColor =
            isSameColor(getColor(variable), color) ||
            (getColor(backgroundVariable) &&
                isSameColor(
                    increaseContrast(getColor(variable), getColor(backgroundVariable)),
                    color
                ));
        return {
            variable: isThemeColor ? variable : undefined,
            role: "outline",
            backgroundVariable,
        };
    }
    const getTextVariable = (textEl) => {
        const headingEl = closestInPreset(textEl, HEADING_SELECTOR);
        if (!headingEl) {
            return { variable: ifColorOf(presetVariable("text"), textEl) };
        }
        // A heading level has the color of all the headings unless it is
        // customized.
        const level = headingEl.tagName[1];
        const fallbackVariable = presetVariable("headings");
        const variable = level === "1" ? fallbackVariable : presetVariable(`h${level}`);
        return { variable: ifColorOf(variable, textEl), fallbackVariable };
    };
    const linkEl = closestInPreset(el, "a");
    if (linkEl) {
        return {
            variable: ifColorOf(presetVariable("link"), el),
            role: "link",
            backgroundVariable,
            textVariable: linkEl.parentElement && getTextVariable(linkEl.parentElement).variable,
        };
    }
    return { ...getTextVariable(el), backgroundVariable };
}

export class AccessibilityCheckerPlugin extends Plugin {
    static id = "accessibilityChecker";
    static dependencies = ["builderActions"];
    static shared = shared(["isActive", "toggle"]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        on_committed_to_history_handlers: () => this.checkLater(),
        on_history_commit_undone_handlers: () => this.checkLater(),
        on_history_commit_redone_handlers: () => this.checkLater(),
    };
    isActive = signal(false);
    showFixes = signal(true);

    setup() {
        this.issueCount = 0;
        /** @type {{ el: HTMLElement, frameEl: HTMLElement }[]} the frames over the page elements */
        this.frames = [];
        this.markersEl = null;
        this.closePopover = null;
        this.checkLater = debounce(() => this.isActive() && this.check(), 300);
        // Theme changes reload the stylesheets after their history step.
        this.addDomListener(this.document, "bundles_reloaded", () => {
            if (this.isActive()) {
                this.check();
            }
        });
        // The markers are fixed, out of the page content: they follow its
        // elements when it scrolls or resizes.
        const refreshPositions = throttleForAnimation(() => this.refreshPositions());
        this.addDomListener(this.document, "scroll", refreshPositions, {
            capture: true,
            passive: true,
        });
        this.addDomListener(this.document.defaultView, "resize", refreshPositions);
        this._cleanups.push(() => {
            this.checkLater.cancel();
            this.clear();
        });
    }

    toggle() {
        if (this.isActive()) {
            this.clear();
            return;
        }
        this.isActive.set(true);
        this.check();
        this.services.dialog.add(AccessibilityCheckerDialog, {
            issueCount: this.issueCount,
            showFixes: this.showFixes(),
            onShowFixesChange: (showFixes) => this.showFixes.set(showFixes),
        });
    }

    /**
     * Check the page, and mark the elements that fail a check. The markers are
     * not part of the page content (#wrapwrap), so that they are neither
     * observed by the history nor saved.
     */
    check() {
        this.closePopover?.();
        const warnings = checkContrasts(
            this.document,
            measureTextContrasts(this.editable),
            getPageTarget,
            (variable, value, colorType) =>
                this.dependencies.builderActions.applyAction("customizeWebsiteColor", {
                    params: { mainParam: variable, colorType },
                    value,
                })
        );
        this.markersEl?.remove();
        this.markersEl = this.document.createElement("div");
        this.markersEl.className = "o_website_accessibility_markers";
        this.frames = [];
        this.issueCount = warnings.length;
        for (const { el, issues, fixes, hints, sharingEls } of warnings) {
            const frameEl = this.addFrame(el, "o_website_accessibility_marker");
            const buttonEl = this.document.createElement("button");
            buttonEl.type = "button";
            buttonEl.className = "o_website_accessibility_marker_button oi";
            buttonEl.dataset.icon = "priority_high";
            buttonEl.setAttribute(
                "aria-label",
                _t("%(text)s, Low contrast", { text: el.textContent.trim() })
            );
            buttonEl.setAttribute("aria-description", issues.join(". "));
            buttonEl.setAttribute("aria-haspopup", "dialog");
            buttonEl.addEventListener("click", () => {
                this.closePopover?.();
                const showFixes = this.showFixes();
                // The other elements using the color to fix are highlighted,
                // so that a fix does not surprise the user.
                const sharedFrameEls = (showFixes ? sharingEls : []).map((sharingEl) =>
                    this.addFrame(sharingEl, "o_website_accessibility_shared_color")
                );
                this.refreshPositions();
                const closePopover = this.services.popover.add(
                    buttonEl,
                    ContrastFixPopover,
                    { issues, fixes: showFixes ? fixes : [], hints: showFixes ? hints : [] },
                    {
                        onClose: () => {
                            sharedFrameEls.forEach((frameEl) => frameEl.remove());
                            this.frames = this.frames.filter(
                                ({ frameEl }) => !sharedFrameEls.includes(frameEl)
                            );
                            if (this.closePopover === closePopover) {
                                this.closePopover = null;
                            }
                        },
                    }
                );
                this.closePopover = closePopover;
            });
            frameEl.append(buttonEl);
        }
        this.document.body.append(this.markersEl);
        this.refreshPositions();
    }

    clear() {
        this.closePopover?.();
        this.markersEl?.remove();
        this.markersEl = null;
        this.frames = [];
        this.issueCount = 0;
        this.isActive.set(false);
    }

    /**
     * @param {HTMLElement} el
     * @param {string} className
     * @returns {HTMLElement} a frame placed over `el`
     */
    addFrame(el, className) {
        const frameEl = this.document.createElement("div");
        frameEl.className = className;
        this.markersEl.append(frameEl);
        this.frames.push({ el, frameEl });
        return frameEl;
    }

    refreshPositions() {
        for (const { el, frameEl } of this.frames) {
            const { top, left, width, height } = el.getBoundingClientRect();
            frameEl.hidden = !width || !height;
            Object.assign(frameEl.style, {
                top: `${top}px`,
                left: `${left}px`,
                width: `${width}px`,
                height: `${height}px`,
            });
        }
    }
}

registry.category("website-plugins").add(AccessibilityCheckerPlugin.id, AccessibilityCheckerPlugin);
