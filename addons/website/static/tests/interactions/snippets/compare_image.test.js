import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { hover, pointerDown, pointerUp, press, queryOne } from "@odoo/hoot-dom";
import { setupInteractionWhiteList } from "@web/../tests/public/helpers";
import { defineStyle } from "@web/../tests/web_test_helpers";
import { startInteractionsWithSnippet } from "../helpers";

setupInteractionWhiteList("website.compare_image");

describe.current.tags("interaction_dev");

beforeEach(() => defineStyle(/* css */ `.s_compare_image_frame { width: 400px; height: 200px; }`));

/**
 * @param {HTMLElement} snippetEl
 * @param {Object} [options]
 * @param {number} [options.position]
 * @param {boolean} [options.isVertical]
 * @param {boolean} [options.isRtl]
 */
function prepareSnippet(snippetEl, { position = 50, isVertical = false, isRtl = false } = {}) {
    snippetEl.style.setProperty("--s_compare_image-position", `${position}%`);
    snippetEl.classList.toggle("s_compare_image_vertical", isVertical);
    if (isRtl) {
        snippetEl.dir = "rtl";
    }
}

/**
 * @param {Parameters<prepareSnippet>[1]} [options]
 */
function startCompareImage(options) {
    return startInteractionsWithSnippet("s_compare_image", {
        processHTML: (containerEl) => prepareSnippet(containerEl.firstElementChild, options),
    });
}

/**
 * @param {number} [dx]
 * @param {number} [dy]
 */
function getPoint(dx = 0, dy = 0) {
    const { left, top, width, height } = queryOne(".s_compare_image_frame").getBoundingClientRect();
    return { x: left + width / 2 + dx, y: top + height / 2 + dy };
}

function getPosition() {
    const snippetEl = queryOne(".s_compare_image");
    const position = parseFloat(snippetEl.style.getPropertyValue("--s_compare_image-position"));
    return `${Math.round(position * 100) / 100}%`;
}

/**
 * @param {number} dx
 * @param {number} dy
 */
async function moveTo(dx, dy) {
    await hover(".s_compare_image_divider", { position: getPoint(dx, dy) });
}

test("a primary-button drag moves the divider with the pointer within the frame, until released", async () => {
    await startCompareImage();

    // Grabbed 50px off-centre, the divider keeps that gap instead of jumping.
    await pointerDown(".s_compare_image_divider", { position: getPoint(50, 0) });
    await moveTo(150, 0);
    expect(getPosition()).toBe("75%");

    await moveTo(-50, 0);
    expect(getPosition()).toBe("25%");

    await moveTo(1000, 0);
    expect(getPosition()).toBe("100%");

    await moveTo(-1000, 0);
    expect(getPosition()).toBe("0%");

    await pointerUp(".s_compare_image_divider", { position: getPoint(-1000, 0) });
    await moveTo(100, 0);
    expect(getPosition()).toBe("0%");

    await pointerDown(".s_compare_image_divider", { position: getPoint(), button: 2 });
    await moveTo(100, 0);
    expect(getPosition()).toBe("0%");
});

test("the vertical divider follows the vertical axis", async () => {
    await startCompareImage({ isVertical: true });
    const dividerEl = queryOne(".s_compare_image_divider");
    expect(dividerEl).toHaveAttribute("aria-orientation", "vertical");

    await pointerDown(dividerEl, { position: getPoint() });
    await moveTo(100, 0);
    expect(getPosition()).toBe("50%");

    await moveTo(0, 50);
    expect(getPosition()).toBe("75%");
    await pointerUp(dividerEl, { position: getPoint(0, 50) });

    dividerEl.focus();
    await press("ArrowDown");
    expect(getPosition()).toBe("76%");
});

test("the horizontal divider is mirrored in RTL", async () => {
    await startCompareImage({ isRtl: true });
    const dividerEl = queryOne(".s_compare_image_divider");

    await pointerDown(dividerEl, { position: getPoint() });
    await moveTo(-100, 0);
    expect(getPosition()).toBe("75%");
    await pointerUp(dividerEl, { position: getPoint(-100, 0) });

    dividerEl.focus();
    await press("ArrowLeft");
    expect(getPosition()).toBe("76%");
});

test("the divider is a slider moved with the arrow keys, Home and End, not with shortcuts", async () => {
    await startCompareImage({ position: 30 });
    const dividerEl = queryOne(".s_compare_image_divider");
    expect(dividerEl).toHaveAttribute("aria-orientation", "horizontal");
    // The divider starts from the initial position set in the editor.
    expect(dividerEl).toHaveAttribute("aria-valuenow", "30");
    expect(dividerEl).toHaveAttribute("aria-valuetext", "30% before, 70% after");

    dividerEl.focus();
    await press("ArrowRight");
    expect(getPosition()).toBe("31%");
    expect(dividerEl).toHaveAttribute("aria-valuenow", "31");
    expect(dividerEl).toHaveAttribute("aria-valuetext", "31% before, 69% after");

    await press("ArrowLeft");
    expect(getPosition()).toBe("30%");

    await press("End");
    expect(getPosition()).toBe("100%");

    await press("Home");
    expect(getPosition()).toBe("0%");
});
