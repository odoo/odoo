import { expect, test } from "@odoo/hoot";
import { queryAll, queryOne, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("masonry image blocks can't be made clickable", async () => {
    await setupWebsiteBuilderWithSnippet("s_masonry_block", { loadIframeBundles: true });
    await contains(":iframe .s_masonry_block .o_grid_item_image").click();
    await waitFor("[data-container-title='Block']");
    expect("[data-action-id='setElementClickable']").toHaveCount(0);
});

test("make a masonry block clickable", async () => {
    await setupWebsiteBuilderWithSnippet("s_masonry_block", { loadIframeBundles: true });
    const blockSelector = ":iframe .s_masonry_block .o_grid_item:last-child";
    await contains(blockSelector).click();
    await contains("[data-action-id='setElementClickable'] input").click();
    await contains("[data-action-id='setElementAnchorUrl'] input").edit("https://www.example.com", {
        confirm: "blur",
    });
    const blockRect = queryOne(blockSelector).getBoundingClientRect();
    expect(`${blockSelector} > a.stretched-link`).toHaveRect(blockRect);
    expect(`${blockSelector} > a.stretched-link`).toHaveAttribute(
        "href",
        "https://www.example.com"
    );
});

test("block hover effects behind the link of a clickable element do not show", async () => {
    await setupWebsiteBuilder(
        `
        <section>
            <div class="s_card">
                <a class="stretched-link" href="#"></a>
                <div class="o_block_hover o_block_hover_zoom_in o_block_hovered covered">Child</div>
                <div><div class="o_block_hover o_block_hover_zoom_in o_block_hovered covered">Nested</div></div>
            </div>
            <div class="o_block_hover o_block_hover_zoom_in o_block_hovered uncovered">Free</div>
        </section>
    `,
        { loadIframeBundles: true }
    );
    expect(":iframe .uncovered").not.toHaveStyle({ transform: "none" });
    for (const coveredEl of queryAll(":iframe .covered")) {
        expect(coveredEl).toHaveStyle({ transform: "none" });
    }
});
