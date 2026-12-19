import { Plugin, shared } from "@html_editor/plugin";
import { signal } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { Tooltip } from "@web/core/tooltip/tooltip";
import { convertCSSColorToRgba } from "@web/core/utils/colors";
import { debounce, throttleForAnimation } from "@web/core/utils/timing";
import { getOwnTextNodes, measureTextContrasts } from "../theme/contrast";
import { checkContrasts, formatIssues } from "../theme/contrast_checks";
import { MIN_TARGET_SIZE } from "../theme/theme_accessibility_warning";
import { AccessibilityCheckerDialog } from "./accessibility_checker_dialog";

// The elements to click whose size depends on the theme.
const TARGET_SELECTOR = ".btn, .form-control, .form-select";

export class AccessibilityCheckerPlugin extends Plugin {
    static id = "accessibilityChecker";
    static shared = shared(["isActive", "toggle"]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        on_committed_to_history_handlers: () => this.checkLater(),
        on_history_commit_undone_handlers: () => this.checkLater(),
        on_history_commit_redone_handlers: () => this.checkLater(),
    };
    isActive = signal(false);
    issueCount = signal(0);

    setup() {
        /** @type {{ el: HTMLElement, frameEl: HTMLElement }[]} the frames over the page elements */
        this.frames = [];
        this.markersEl = null;
        this.removeTooltip = null;
        this.checkLater = debounce(() => this.isActive() && this.check(), 300);
        // Theme changes reload the stylesheets after their history step.
        this.addDomListener(this.document, "bundles_reloaded", () => {
            if (this.isActive()) {
                this.check();
            }
        });
        // The markers are fixed, out of the page content: they follow its
        // elements when it scrolls, resizes or moves.
        const refreshPositions = throttleForAnimation(() => this.refreshPositions());
        this.resizeObserver = new ResizeObserver(refreshPositions);
        for (const type of ["scroll", "transitionend", "animationend"]) {
            this.addDomListener(this.document, type, refreshPositions, {
                capture: true,
                passive: true,
            });
        }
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
        this.services.dialog.add(AccessibilityCheckerDialog, { issueCount: this.issueCount });
    }

    /**
     * Check the page, and mark the elements that fail a check. The markers are
     * not part of the page content (#wrapwrap), so that they are neither
     * observed by the history nor saved.
     */
    check() {
        /** @type {Map<HTMLElement, import("../theme/contrast_checks").AccessibilityIssue[]>} */
        const issuesByEl = new Map();
        const addIssues = (el, issues) =>
            issuesByEl.set(el, [...(issuesByEl.get(el) || []), ...issues]);
        for (const { el, issues } of checkContrasts(
            this.document,
            measureTextContrasts(this.editable),
            // No fix is suggested on the page: the role only tells which
            // colors lack contrast, and that the links are to compare with the
            // text around them.
            (el) => {
                const buttonEl = el.closest(".btn");
                if (buttonEl) {
                    const background = convertCSSColorToRgba(
                        this.window.getComputedStyle(buttonEl).backgroundColor
                    );
                    return { role: background?.opacity ? "button" : "outline" };
                }
                return el.closest("a") ? { role: "link" } : {};
            }
        )) {
            // The issues of a button are gathered on it.
            addIssues(el.closest(TARGET_SELECTOR) || el, issues);
        }
        // The clickable area of the buttons and the input fields needs at
        // least 24 x 24 px (WCAG 2.5.8).
        for (const el of this.editable.querySelectorAll(TARGET_SELECTOR)) {
            const { width, height } = el.getBoundingClientRect();
            if (width && height && (width < MIN_TARGET_SIZE || height < MIN_TARGET_SIZE)) {
                const sizes = {
                    width: Math.round(width * 10) / 10,
                    height: Math.round(height * 10) / 10,
                };
                // Only the failing dimension is told.
                const value =
                    width >= MIN_TARGET_SIZE
                        ? _t("Height: %(height)s px (minimum 24 px)", sizes)
                        : height >= MIN_TARGET_SIZE
                        ? _t("Width: %(width)s px (minimum 24 px)", sizes)
                        : _t("Size: %(width)s × %(height)s px (minimum 24 × 24 px)", sizes);
                addIssues(el, [
                    {
                        description: el.matches(".btn")
                            ? _t("Button too small to click easily.")
                            : _t("Field too small to click easily."),
                        value,
                        fix: _t("Increase its padding or font size."),
                    },
                ]);
            }
        }

        this.removeMarkers();
        this.markersEl = this.document.createElement("div");
        this.markersEl.className = "o_website_accessibility_markers";
        this.issueCount.set(issuesByEl.size);
        for (const [el, issues] of issuesByEl) {
            const frameEl = this.document.createElement("div");
            frameEl.className = "o_website_accessibility_marker";
            this.markersEl.append(frameEl);
            this.frames.push({ el, frameEl });
            this.resizeObserver.observe(el);
            const buttonEl = this.document.createElement("button");
            buttonEl.type = "button";
            buttonEl.className = "o_website_accessibility_marker_button oi";
            buttonEl.dataset.icon = "priority_high";
            buttonEl.setAttribute(
                "aria-label",
                _t("%(text)s, Accessibility issue", {
                    text: el.textContent.trim() || el.getAttribute("placeholder") || el.tagName,
                })
            );
            buttonEl.setAttribute("aria-description", formatIssues(issues));
            // The issue is told on hover, as there is nothing to do on the
            // page: the quick fixes are for the color presets only.
            const openTooltip = () => {
                this.closeTooltip();
                this.removeTooltip = this.services.popover.add(
                    buttonEl,
                    Tooltip,
                    { template: "website.AccessibilityIssues", info: { issues } },
                    { role: "tooltip", position: "top" }
                );
            };
            buttonEl.addEventListener("mouseenter", openTooltip);
            buttonEl.addEventListener("focus", openTooltip);
            buttonEl.addEventListener("mouseleave", () => this.closeTooltip());
            buttonEl.addEventListener("blur", () => this.closeTooltip());
            frameEl.append(buttonEl);
        }
        this.document.body.append(this.markersEl);
        // The page content moves when the blocks above it resize.
        this.resizeObserver.observe(this.editable);
        this.refreshPositions();
    }

    closeTooltip() {
        this.removeTooltip?.();
        this.removeTooltip = null;
    }

    removeMarkers() {
        this.closeTooltip();
        this.resizeObserver.disconnect();
        this.markersEl?.remove();
        this.markersEl = null;
        this.frames = [];
    }

    clear() {
        this.removeMarkers();
        this.issueCount.set(0);
        this.isActive.set(false);
    }

    refreshPositions() {
        const range = this.document.createRange();
        for (const { el, frameEl } of this.frames) {
            // A text is framed, not its whole block, so that the marker is
            // next to it.
            const textNodes = el.matches(TARGET_SELECTOR) ? [] : getOwnTextNodes(el);
            let rect = el.getBoundingClientRect();
            if (textNodes.length) {
                range.setStartBefore(textNodes[0]);
                range.setEndAfter(textNodes.at(-1));
                rect = range.getBoundingClientRect();
            }
            const { top, left, width, height } = rect;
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
