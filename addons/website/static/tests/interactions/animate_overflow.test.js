import { startInteractions, setupInteractionWhiteList } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { hover, manuallyDispatchProgrammaticEvent, queryOne } from "@odoo/hoot-dom";
import { mockMatchMedia } from "@odoo/hoot-mock";

setupInteractionWhiteList("website.animate_overflow");

describe.current.tags("interaction_dev");

test("animate_overflow adds class during animations", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap">
            <div class="o_animate"/>
        </div>
    `);
    expect(core.interactions).toHaveLength(1);
    const htmlEl = document.documentElement;
    expect(htmlEl).not.toHaveClass("o_wanim_overflow_xy_hidden");
    const animatedEl = queryOne(".o_animate");
    animatedEl.classList.add("o_animating");
    await manuallyDispatchProgrammaticEvent(animatedEl, "updatecontent");
    expect(htmlEl).toHaveClass("o_wanim_overflow_xy_hidden");
    animatedEl.classList.remove("o_animating");
    await manuallyDispatchProgrammaticEvent(animatedEl, "updatecontent");
    expect(htmlEl).not.toHaveClass("o_wanim_overflow_xy_hidden");
});

test("animate_overflow always adds class if there are transforms", async () => {
    const { core } = await startInteractions(`
        <div id="wrapwrap">
            <div class="o_animate" style="transform: translateY(10px)"/>
        </div>
    `);
    expect(core.interactions).toHaveLength(1);
    expect(document.documentElement).toHaveClass("o_wanim_overflow_xy_hidden");
});

test("animate_overflow adds class while a block hover effect moves it", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "no-preference" });
    await startInteractions(`
        <div id="wrapwrap">
            <div class="o_block_hover o_block_hover_zoom_in"><span>Block</span></div>
            <div class="other">Other</div>
        </div>
    `);
    const htmlEl = document.documentElement;
    const blockEl = queryOne(".o_block_hover");
    await hover(".o_block_hover span");
    expect(htmlEl).toHaveClass("o_block_hover_overflow_x_hidden");
    // Not the class of the animations, which would unstick the sticky
    // elements on RTL pages while the block is hovered.
    expect(htmlEl).not.toHaveClass("o_wanim_overflow_xy_hidden");

    // Still going back to rest.
    blockEl.style.transform = "scale(1.05)";
    await hover(".other");
    expect(htmlEl).toHaveClass("o_block_hover_overflow_x_hidden");
    blockEl.style.removeProperty("transform");
    await manuallyDispatchProgrammaticEvent(blockEl, "transitionend");
    expect(htmlEl).not.toHaveClass("o_block_hover_overflow_x_hidden");

    // The effect can be removed while hovered, without transition event (e.g.
    // undo in edit mode).
    await hover(".o_block_hover span");
    expect(htmlEl).toHaveClass("o_block_hover_overflow_x_hidden");
    blockEl.classList.remove("o_block_hover_zoom_in");
    await hover(".other");
    expect(htmlEl).not.toHaveClass("o_block_hover_overflow_x_hidden");
});

test("animate_overflow does not add class on hover when motion is reduced", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "reduce" });
    await startInteractions(`
        <div id="wrapwrap">
            <div class="o_block_hover o_block_hover_zoom_in"><span>Block</span></div>
        </div>
    `);
    await hover(".o_block_hover span");
    expect(document.documentElement).not.toHaveClass("o_block_hover_overflow_x_hidden");
});
