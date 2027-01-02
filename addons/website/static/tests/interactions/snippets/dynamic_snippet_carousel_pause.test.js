import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click } from "@odoo/hoot-dom";

import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList(["website.dynamic_snippet_carousel", "website.carousel_slider"]);

describe.current.tags("interaction_dev");

function getTemplate() {
    return /* xml */ `
        <div id="wrapwrap">
            <section data-snippet="s_dynamic_snippet_carousel" class="s_dynamic_snippet_carousel s_dynamic"
                    data-filter-id="1"
                    data-template-key="website.dynamic_filter_template_test_item"
                    data-number-of-records="16"
                    data-carousel-interval="5000">
                <div class="container">
                    <div class="row s_nb_column_fixed">
                        <section class="s_dynamic_snippet_content oe_unremovable oe_unmovable o_not_editable col">
                            <div class="dynamic_snippet_template"></div>
                        </section>
                    </div>
                </div>
            </section>
        </div>
    `;
}

function mockRecords() {
    onRpc("/website/snippet/filters", () =>
        [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `<div>Test Record ${i}</div>`)
    );
}

test.tags("desktop");
test("dynamic carousel pause button pauses and resumes the slides", async () => {
    mockRecords();
    await startInteractions(getTemplate());
    expect(".o_carousel_pause").toHaveCount(1);
    const innerId = document.querySelector(".carousel-inner").id;
    expect(".o_carousel_pause").toHaveAttribute("aria-controls", innerId);
    expect(".o_carousel_pause").toHaveAttribute("title", "Pause slides");
    expect(".o_carousel_pause_icon").toHaveAttribute("data-icon", "pause");

    await click(".o_carousel_pause");
    await animationFrame();
    expect(".o_carousel_pause").toHaveAttribute("title", "Play slides");
    expect(".o_carousel_pause_icon").toHaveAttribute("data-icon", "play_arrow");
    expect(".o_carousel_pause .visually-hidden").toHaveText("Play slides");

    await click(".o_carousel_pause");
    await animationFrame();
    expect(".o_carousel_pause").toHaveAttribute("title", "Pause slides");
    expect(".o_carousel_pause_icon").toHaveAttribute("data-icon", "pause");
});
