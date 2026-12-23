import {
    isElementVerticallyInViewportOf,
    startInteractions,
    setupInteractionWhiteList,
} from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click, queryOne } from "@odoo/hoot-dom";
import { advanceTime, mockMatchMedia } from "@odoo/hoot-mock";

setupInteractionWhiteList("website.anchor_slide");

describe.current.tags("interaction_dev");

test("anchor_slide does nothing if there is no href", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap">
            <a id="somewhere"/>
        </div>
    `);
    expect(core.interactions).toHaveLength(0);
});

test("anchor_slide scrolls to targetted location", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap" style="overflow: scroll; width: 500px; max-height: 500px;">
            <a href="#target">Click here</a>
            <div style="min-height: 2000px;">Tall stuff</div>
            <div id="target">Target</div>
        </div>
    `);
    const scrollEl = queryOne("#wrapwrap");
    const targetEl = queryOne("div#target");
    expect(core.interactions).toHaveLength(1);
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(false);
    click("a[href]"); // Intentionally not awaited
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(false);
    await animationFrame();
    await advanceTime(500); // Duration defined in AnchorSlide.
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(true);
});

const ANCHOR_TEMPLATE = `
    <div id="wrapwrap" style="overflow: scroll; width: 500px; max-height: 500px;">
        <a href="#target" style="display: block; height: 20px;">Click here</a>
        <div style="height: 2000px;">Tall stuff</div>
        <div id="target" data-anchor="true">Target</div>
        <div style="height: 2000px;">Tall stuff</div>
    </div>
`;

test("anchor_slide animates the scroll without reduced motion", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "no-preference" });
    await startInteractions(ANCHOR_TEMPLATE);
    const scrollEl = queryOne("#wrapwrap");
    await click("a[href]");
    await advanceTime(100);
    expect(scrollEl.scrollTop).toBeGreaterThan(0);
    expect(scrollEl.scrollTop).toBeLessThan(1000);
    await advanceTime(500);
    expect(scrollEl.scrollTop).toBe(2020);
});

test("anchor_slide jumps to the target with reduced motion", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "reduce" });
    await startInteractions(ANCHOR_TEMPLATE);
    const scrollEl = queryOne("#wrapwrap");
    await click("a[href]");
    await animationFrame();
    expect(scrollEl.scrollTop).toBe(2020);
});

test("anchor_slide follows a layout change after a reduced motion jump", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "reduce" });
    await startInteractions(ANCHOR_TEMPLATE);
    const scrollEl = queryOne("#wrapwrap");
    await click("a[href]");
    await animationFrame();
    expect(scrollEl.scrollTop).toBe(2020);
    queryOne("#wrapwrap > div:not(#target):first-of-type").style.height = "1900px";
    await advanceTime(500);
    expect(scrollEl.scrollTop).toBe(1920);
});

test("without anchor_slide, instantly reach the targetted location", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap" style="overflow: scroll; width: 500px; max-height: 100%;">
            <a href="#target">Click here</a>
            <div style="min-height: 2000px;">Tall stuff</div>
            <div id="target">Target</div>
        </div>
    `);
    const scrollEl = queryOne("#wrapwrap");
    const targetEl = queryOne("div#target");
    expect(core.interactions).toHaveLength(1);
    core.stopInteractions();
    expect(core.interactions).toHaveLength(0);
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(false);
    click("a[href]"); // Intentionally not awaited
    await animationFrame();
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(true);
});

test("anchor_slide scrolls to targetted location - with non-ASCII7 characters", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap" style="overflow: scroll; width: 500px; max-height: 500px;">
            <a href="#ok%C3%A9%25">Click here</a>
            <div style="min-height: 2000px;">Tall stuff</div>
            <div class="target" id="ok%C3%A9%25"}">Target</div>
        </div>
    `);
    const scrollEl = queryOne("#wrapwrap");
    const targetEl = queryOne("div.target");
    expect(core.interactions).toHaveLength(1);
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(false);
    click("a[href]"); // Intentionally not awaited
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(false);
    await animationFrame();
    await advanceTime(500); // Duration defined in AnchorSlide.
    expect(isElementVerticallyInViewportOf(targetEl, scrollEl)).toBe(true);
});
