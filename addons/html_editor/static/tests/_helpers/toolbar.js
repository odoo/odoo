import { expect } from "@odoo/hoot";
import { queryAll, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";

export async function expandToolbar() {
    await contains(".o-we-toolbar .btn[name='expand_toolbar'").click();
    await waitFor(".o-we-toolbar[data-namespace='expanded']");
}

/**
 * Checks the `aria-pressed` and `aria-expanded` attributes of every button
 * currently displayed in the toolbar, based on the toolbar items declared by
 * the plugins:
 * - buttons opening a popup (dropdowns, color selectors) rely on
 *   `aria-expanded` instead of `aria-pressed`: it must match whether the popup
 *   is open (`show` class for dropdowns, `active` class for color selectors),
 * - buttons whose item defines `isActive` are toggle buttons: they must have
 *   `aria-pressed` matching their `active` state,
 * - other buttons are not toggle buttons and must not have `aria-pressed`.
 *
 * @param {import("@html_editor/editor").Editor} editor
 */
export function expectConsistentAriaStates(editor) {
    const toggleButtonIds = new Set(
        editor
            .getResource("toolbar_items")
            .filter((item) => !item.Component && "isActive" in item)
            .map((item) => item.id)
    );
    const buttons = queryAll(".o-we-toolbar .btn");
    expect(buttons.length).toBeGreaterThan(0, { message: "toolbar should have buttons" });
    for (const el of buttons) {
        const name = el.getAttribute("name");
        const label = name || el.className;
        if (el.hasAttribute("aria-expanded")) {
            const isOpen = el.classList.contains("show") || el.classList.contains("active");
            expect(el).toHaveAttribute("aria-expanded", isOpen ? "true" : "false", {
                message: `"${label}" popup should be ${isOpen ? "open" : "closed"}`,
            });
            expect(el).not.toHaveAttribute("aria-pressed", undefined, {
                message: `"${label}" opens a popup and is not a toggle button`,
            });
        } else if (toggleButtonIds.has(name)) {
            expect(el).toHaveAttribute(
                "aria-pressed",
                el.classList.contains("active") ? "true" : "false",
                { message: `"${label}" is a toggle button` }
            );
        } else {
            expect(el).not.toHaveAttribute("aria-pressed", undefined, {
                message: `"${label}" is not a toggle button`,
            });
        }
    }
}
