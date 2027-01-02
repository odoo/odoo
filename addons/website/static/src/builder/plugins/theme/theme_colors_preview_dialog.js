import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { findLowContrastElements } from "./contrast";

const WARNING_CLASS = "o_website_theme_colors_preview_contrast_warning";
const LOW_CONTRAST_CLASS = "o_website_theme_colors_preview_low_contrast";
const LABEL_CLASS = "o_website_theme_colors_preview_label";

class ContrastIssuesPopover extends Component {
    static template = "website.ContrastIssuesPopover";
    props = useProps({
        issues: t.array(t.object({ description: t.string(), value: t.string(), fix: t.string() })),
        // Popover service
        close: t.function(),
    });
}

export class ThemeColorsPreviewDialog extends Component {
    static template = "website.ThemeColorsPreviewDialog";
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        onIframeLoad: t.function(),
    });
    hasLowContrast = signal(false);
    areLinksNeverUnderlined = signal(false);

    setup() {
        this.hotkey = usePlugin(HotkeyPlugin);
        this.issuesPopover = usePopover(ContrastIssuesPopover);
    }

    onIframeLoad(ev) {
        this.hotkey.registerIframe(ev.target);
        const previewDocument = ev.target.contentDocument;
        this.props.onIframeLoad(previewDocument);
        this.markLowContrastElements(previewDocument.body);
        // Theme color changes reload the stylesheets of the preview.
        previewDocument.addEventListener("bundles_reloaded", () => {
            this.issuesPopover.close();
            this.markLowContrastElements(previewDocument.body);
        });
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
        const linkUnderline = getCSSVariableValue(
            "link-underline",
            getHtmlStyle(rootEl.ownerDocument)
        );
        this.areLinksNeverUnderlined.set(linkUnderline === "'never'");
        for (const labelEl of rootEl.querySelectorAll(`.${LABEL_CLASS}`)) {
            // A link can lack contrast with both its background and its text.
            const lowContrastsByEl = Map.groupBy(
                findLowContrastElements(labelEl.parentElement),
                ({ el }) => el
            );
            for (const [el, lowContrasts] of lowContrastsByEl) {
                this.addWarning(el, lowContrasts, labelEl.textContent.trim());
            }
        }
        this.hasLowContrast.set(Boolean(rootEl.querySelector(`.${WARNING_CLASS}`)));
    }

    /**
     * @param {HTMLElement} el
     * @param {{ ratio: number, threshold: number, isAgainstText: boolean }[]} lowContrasts
     * @param {string} group
     */
    addWarning(el, lowContrasts, group) {
        const doc = el.ownerDocument;
        // Tell which colors lack contrast and which ones to change, without
        // suggesting a value: the user knows best which color to keep. The
        // first issue matching the element applies.
        const issue = [
            {
                selector: "[class*='btn-outline-']",
                description: _t("Button blends into its background."),
                fix: _t("Change the button, background or theme color."),
            },
            {
                selector: ".btn",
                description: _t("Button text blends into the button."),
                fix: _t("Change the button or theme color."),
            },
            {
                selector: ".badge",
                description: _t("Badge text blends into the badge."),
                fix: _t("Change the status color."),
            },
            {
                selector: "a",
                description: _t("Link blends into its background."),
                fix: _t("Change the link, background or theme color."),
            },
            {
                selector: "h1, h2, h3, h4, h5, h6",
                description: _t("Heading blends into its background."),
                fix: _t("Change the heading, background or theme color."),
            },
            {
                selector: "*",
                description: _t("Text blends into its background."),
                fix: _t("Change the text, background or theme color."),
            },
        ].find(({ selector }) => el.closest(selector));
        const issues = lowContrasts.map(({ ratio, threshold, isAgainstText }) => ({
            description: isAgainstText
                ? _t("Link blends into the nearby text.")
                : issue.description,
            value: _t("Contrast: %(actualRatio)s (minimum %(thresholdRatio)s)", {
                // Rounding up could display a failing ratio as the minimum.
                actualRatio: `${Math.floor(ratio * 100) / 100}:1`,
                thresholdRatio: `${threshold}:1`,
            }),
            fix: isAgainstText
                ? _t("Change the link or text color, or underline links.")
                : issue.fix,
        }));
        const warningEl = doc.createElement("button");
        warningEl.type = "button";
        warningEl.className = WARNING_CLASS;
        warningEl.setAttribute(
            "aria-label",
            _t("%(group)s, %(text)s, Low contrast", { group, text: el.textContent.trim() })
        );
        warningEl.setAttribute(
            "aria-description",
            issues.map(({ description, value, fix }) => `${description} ${value}. ${fix}`).join(" ")
        );
        warningEl.addEventListener("click", () => this.issuesPopover.open(warningEl, { issues }));
        const iconEl = doc.createElement("span");
        iconEl.className = "oi";
        iconEl.dataset.icon = "priority_high";
        iconEl.ariaHidden = "true";
        warningEl.append(iconEl);
        el.classList.add(LOW_CONTRAST_CLASS);
        el.append(warningEl);
    }
}
