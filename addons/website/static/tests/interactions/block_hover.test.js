import { startInteractions, setupInteractionWhiteList } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { hover, manuallyDispatchProgrammaticEvent, queryOne } from "@odoo/hoot-dom";

setupInteractionWhiteList("website.block_hover");

describe.current.tags("interaction_dev");

test("block_hover keeps a moved block hovered while the pointer stays where it is at rest", async () => {
    await startInteractions(`
        <div class="wrapper" style="padding: 50px;">
            <div class="o_block_hover o_block_hover_slide" style="height: 100px; transform: translateY(-20px);">Block</div>
        </div>
    `);
    const blockEl = queryOne(".o_block_hover");
    const { left, bottom } = blockEl.getBoundingClientRect();
    await hover(".o_block_hover");
    expect(blockEl).toHaveClass("o_block_hovered");

    // Under the block at rest, but no more under the moved block.
    await hover(".wrapper", { position: { x: left + 10, y: bottom + 10 } });
    expect(blockEl).toHaveClass("o_block_hovered");

    await hover(".wrapper", { position: { x: left + 10, y: bottom + 30 } });
    expect(blockEl).not.toHaveClass("o_block_hovered");
});

test("block_hover ends the hover when a mouse leaves the page, not a touch", async () => {
    await startInteractions(`
        <div class="o_block_hover o_block_hover_zoom_in">Block</div>
    `);
    const blockEl = queryOne(".o_block_hover");
    await hover(".o_block_hover");
    expect(blockEl).toHaveClass("o_block_hovered");

    await manuallyDispatchProgrammaticEvent(blockEl, "pointerout", {
        bubbles: true,
        pointerType: "touch",
    });
    expect(blockEl).toHaveClass("o_block_hovered");

    await manuallyDispatchProgrammaticEvent(blockEl, "pointerout", {
        bubbles: true,
        pointerType: "mouse",
    });
    expect(blockEl).not.toHaveClass("o_block_hovered");
});
