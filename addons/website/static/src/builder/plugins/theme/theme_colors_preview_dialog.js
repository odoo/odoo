import { getCSSVariableValue } from "@html_editor/utils/formatting";
import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { measureTextContrasts } from "./contrast";
import { checkContrasts } from "./contrast_checks";
import { ContrastFixPopover } from "./contrast_fix_popover";

const WARNING_CLASS = "o_website_theme_colors_preview_contrast_warning";
const LOW_CONTRAST_CLASS = "o_website_theme_colors_preview_low_contrast";
const SHARED_COLOR_CLASS = "o_website_theme_colors_preview_shared_color";
const LABEL_CLASS = "o_website_theme_colors_preview_label";

/**
 * The preview elements tell which theme color they use, and how, to find the
 * value that fixes them.
 *
 * @param {HTMLElement} el
 * @returns {import("./contrast_checks").ContrastTarget}
 */
function getPreviewTarget(el) {
    return {
        variable: el.dataset.contrastColor,
        fallbackVariable: el.dataset.contrastColorFallback,
        colorType: el.dataset.contrastColorType,
        role: el.dataset.contrastRole,
        backgroundVariable: el.closest("[data-contrast-background]")?.dataset.contrastBackground,
        textVariable: el.parentElement.closest("[data-contrast-color]")?.dataset.contrastColor,
    };
}

export class ThemeColorsPreviewDialog extends Component {
    static template = "website.ThemeColorsPreviewDialog";
    static components = { Dialog };
    props = useProps({
        applyColor: t.function(),
        close: t.function(),
        onIframeLoad: t.function(),
    });
    hasLowContrast = signal(false);
    areLinksNeverUnderlined = signal(false);
    showFixes = signal(true);

    setup() {
        this.hotkey = usePlugin(HotkeyPlugin);
        this.fixPopover = usePopover(ContrastFixPopover, {
            onClose: () =>
                this.previewDocument
                    ?.querySelectorAll(`.${SHARED_COLOR_CLASS}`)
                    .forEach((el) => el.classList.remove(SHARED_COLOR_CLASS)),
        });
    }

    onIframeLoad(ev) {
        this.hotkey.registerIframe(ev.target);
        this.previewDocument = ev.target.contentDocument;
        this.props.onIframeLoad(this.previewDocument);
        this.markLowContrastElements(this.previewDocument.body);
        // Theme color changes reload the stylesheets of the preview.
        this.previewDocument.addEventListener("bundles_reloaded", () => {
            this.fixPopover.close();
            this.markLowContrastElements(this.previewDocument.body);
        });
    }

    onShowFixesChange(ev) {
        this.showFixes.set(ev.target.checked);
        this.fixPopover.close();
    }

    /**
     * Mark the text of `rootEl` that is not contrasted enough with a warning icon.
     *
     * @param {HTMLElement} rootEl
     */
    markLowContrastElements(rootEl) {
        rootEl.querySelectorAll(`.${WARNING_CLASS}`).forEach((el) => el.remove());
        rootEl
            .querySelectorAll(`.${LOW_CONTRAST_CLASS}`)
            .forEach((el) => el.classList.remove(LOW_CONTRAST_CLASS));
        const doc = rootEl.ownerDocument;
        const rootStyle = doc.defaultView.getComputedStyle(doc.documentElement);
        this.areLinksNeverUnderlined.set(
            getCSSVariableValue("link-underline", rootStyle).replace(/['"]/g, "") === "never"
        );
        const groups = new Map();
        const measures = [];
        for (const labelEl of rootEl.querySelectorAll(`.${LABEL_CLASS}`)) {
            for (const measure of measureTextContrasts(labelEl.parentElement)) {
                groups.set(measure.el, labelEl.textContent.trim());
                measures.push(measure);
            }
        }
        for (const warning of checkContrasts(
            doc,
            measures,
            getPreviewTarget,
            this.props.applyColor
        )) {
            this.addWarning(warning, groups.get(warning.el));
        }
        this.hasLowContrast.set(Boolean(rootEl.querySelector(`.${WARNING_CLASS}`)));
    }

    /**
     * @param {import("./contrast_checks").ContrastWarning} warning
     * @param {string} group
     */
    addWarning({ el, issues, fixes, hints, sharingEls }, group) {
        const doc = el.ownerDocument;
        const warningEl = doc.createElement("button");
        warningEl.type = "button";
        warningEl.className = WARNING_CLASS;
        warningEl.setAttribute(
            "aria-label",
            _t("%(group)s, %(text)s, Low contrast", { group, text: el.textContent.trim() })
        );
        warningEl.setAttribute("aria-description", issues.join(". "));
        warningEl.setAttribute("aria-haspopup", "dialog");
        warningEl.addEventListener("click", () => {
            if (!this.showFixes()) {
                this.fixPopover.open(warningEl, { issues });
                return;
            }
            this.fixPopover.open(warningEl, { issues, fixes, hints });
            // After opening, as opening closes the previous popover, which
            // removes the highlight.
            sharingEls.forEach((sharingEl) => sharingEl.classList.add(SHARED_COLOR_CLASS));
        });
        const iconEl = doc.createElement("span");
        iconEl.className = "oi";
        iconEl.dataset.icon = "priority_high";
        iconEl.ariaHidden = "true";
        warningEl.append(iconEl);
        el.classList.add(LOW_CONTRAST_CLASS);
        el.append(warningEl);
    }
}
