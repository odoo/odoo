import { Plugin, shared } from "@html_editor/plugin";
import { signal } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { debounce, throttleForAnimation } from "@web/core/utils/timing";
import { getOwnTextNodes, measureTextContrasts } from "../theme/contrast";
import { checkContrasts } from "../theme/contrast_checks";
import { ContrastFixPopover } from "../theme/contrast_fix_popover";
import { AccessibilityCheckerDialog } from "./accessibility_checker_dialog";

// The elements to click whose size depends on the theme.
const TARGET_SELECTOR = ".btn, .form-control, .form-select";
// WCAG 2.5.8 Target Size (Minimum), in px.
const MIN_TARGET_SIZE = 24;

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
        this.closePopover = null;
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
        this.closePopover?.();
        /** @type {Map<HTMLElement, string[]>} */
        const issuesByEl = new Map();
        const addIssues = (el, issues) =>
            issuesByEl.set(el, [...(issuesByEl.get(el) || []), ...issues]);
        for (const { el, issues } of checkContrasts(
            this.document,
            measureTextContrasts(this.editable),
            // No fix is suggested on the page: only the links need to be told
            // apart, to be compared with the text around them.
            (el) => (el.closest("a:not(.btn)") ? { role: "link" } : {})
        )) {
            // The issues of a button are gathered on it.
            addIssues(el.closest(TARGET_SELECTOR) || el, issues);
        }
        // The clickable area of the buttons and the input fields needs at
        // least 24 x 24 px (WCAG 2.5.8).
        for (const el of this.editable.querySelectorAll(TARGET_SELECTOR)) {
            const { width, height } = el.getBoundingClientRect();
            if (width && height && (width < MIN_TARGET_SIZE || height < MIN_TARGET_SIZE)) {
                addIssues(el, [
                    _t("Size: %(width)s × %(height)s px (minimum 24 × 24 px)", {
                        width: Math.round(width * 10) / 10,
                        height: Math.round(height * 10) / 10,
                    }),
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
            buttonEl.setAttribute("aria-description", issues.join(". "));
            buttonEl.setAttribute("aria-haspopup", "dialog");
            buttonEl.addEventListener("click", () => {
                this.closePopover?.();
                const closePopover = this.services.popover.add(
                    buttonEl,
                    ContrastFixPopover,
                    { issues },
                    {
                        onClose: () => {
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
        // The page content moves when the blocks above it resize.
        this.resizeObserver.observe(this.editable);
        this.refreshPositions();
    }

    removeMarkers() {
        this.closePopover?.();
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
