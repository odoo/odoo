import { animationFrame } from "@odoo/hoot-mock";
import { browser } from "@web/core/browser/browser";
import { utils } from "@web/core/ui/ui_utils";
import { patch } from "@web/core/utils/patch";

export function isSmall() {
    return utils.isSmall();
}

/**
 * Replaces the visual viewport by a fake one, as large as the window. Its
 * height can then be reduced with {@link resizeVisualViewport}, e.g. to
 * simulate a virtual keyboard.
 *
 * @returns {EventTarget & { width: number, height: number, offsetTop: number }}
 */
export function mockVisualViewport() {
    const visualViewport = Object.assign(new EventTarget(), {
        width: browser.innerWidth,
        height: browser.innerHeight,
        offsetTop: 0,
    });
    patch(browser, { visualViewport });
    return visualViewport;
}

/**
 * @param {ReturnType<typeof mockVisualViewport>} visualViewport
 * @param {number} height
 */
export async function resizeVisualViewport(visualViewport, height) {
    visualViewport.height = height;
    visualViewport.dispatchEvent(new Event("resize"));
    await animationFrame();
}
