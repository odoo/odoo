import { useDomState } from "@html_builder/core/utils";
import { Component, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { ContrastFixPopover } from "./contrast_fix_popover";

// WCAG 2.5.8 Target Size (Minimum), in px.
export const MIN_TARGET_SIZE = 24;
const TARGETS = {
    button: {
        tagName: "button",
        className: "btn btn-primary",
        sizes: {
            sm: { className: "btn-sm", description: _t("Small buttons are hard to click.") },
            md: { className: "", description: _t("Buttons are hard to click.") },
            lg: { className: "btn-lg", description: _t("Large buttons are hard to click.") },
        },
    },
    input: {
        tagName: "input",
        className: "form-control",
        sizes: {
            sm: {
                className: "form-control-sm",
                description: _t("Small input fields are hard to click."),
            },
            md: { className: "", description: _t("Input fields are hard to click.") },
            lg: {
                className: "form-control-lg",
                description: _t("Large input fields are hard to click."),
            },
        },
    },
};

/**
 * Check that the padding and the font size of the theme give the buttons or
 * the input fields of each size the height visitors need to click them
 * easily. Fixing the theme avoids the issue wherever they are used, as long
 * as their padding and font size are not overridden.
 *
 * @param {Document} doc the document of the page
 * @param {"button"|"input"} type
 * @returns {Object<"sm"|"md"|"lg"|"all", import("./contrast_checks").AccessibilityIssue[]>}
 *   the issues of each size, and of all of them, updated with the theme
 */
export function useTargetSizeIssues(doc, type) {
    return useDomState(() => {
        const { tagName, className, sizes } = TARGETS[type];
        // Their height only depends on the theme: one of each size is
        // measured out of the page content.
        const probeEl = doc.createElement("div");
        probeEl.style.cssText =
            "position: fixed; top: 0; left: 0; width: 320px; visibility: hidden;" +
            "pointer-events: none;";
        doc.body.append(probeEl);
        const state = { all: [] };
        for (const [size, { className: sizeClassName, description }] of Object.entries(sizes)) {
            const targetEl = doc.createElement(tagName);
            targetEl.className = `${className} ${sizeClassName}`;
            if (tagName === "button") {
                targetEl.textContent = "A";
            }
            probeEl.append(targetEl);
            const { height } = targetEl.getBoundingClientRect();
            const padding = parseFloat(doc.defaultView.getComputedStyle(targetEl).paddingTop);
            state[size] =
                height < MIN_TARGET_SIZE
                    ? [
                          {
                              description,
                              value: _t("Height: %(height)s px (minimum 24 px)", {
                                  height: Math.round(height * 10) / 10,
                              }),
                              fix: _t("Use a vertical padding of %(padding)s px or more.", {
                                  padding: Math.ceil(padding + (MIN_TARGET_SIZE - height) / 2),
                              }),
                          },
                      ]
                    : [];
            state.all.push(...state[size]);
        }
        probeEl.remove();
        return state;
    });
}

/**
 * A warning icon in a theme option, that tells the accessibility issues of
 * the option in a popover.
 */
export class ThemeAccessibilityWarning extends Component {
    static template = "website.ThemeAccessibilityWarning";
    props = useProps({
        issues: t.array(t.object({ description: t.string(), value: t.string(), fix: t.string() })),
    });

    setup() {
        this.popover = usePopover(ContrastFixPopover);
    }
}
