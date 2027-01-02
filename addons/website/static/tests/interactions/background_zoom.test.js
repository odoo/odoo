import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { startInteractions, setupInteractionWhiteList } from "@web/../tests/public/helpers";

setupInteractionWhiteList("website.background_zoom");

describe.current.tags("interaction_dev");

// The 200x100 image: covering a 1000x1000 section needs a 10x scale (2000x1000).
const IMG = `data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='200' height='100'/>`;

test("background_zoom sizes the image as cover x zoom", async () => {
    const { core } = await startInteractions(`
        <section class="oe_img_bg o_bg_img_opt_zoom"
            style="width: 1000px; height: 1000px; background-image: url(&quot;${IMG}&quot;); --o-bg-zoom: 150;"/>
    `);
    expect(core.interactions).toHaveLength(1);
    const el = queryOne("section");
    expect(el.style.getPropertyValue("--o-bg-zoom-size")).toBe("3000px 1500px");

    el.style.width = "4000px"; // Now the width is the limiting dimension.
    core.interactions[0].interaction.updateSize();
    core.interactions[0].interaction.updateContent();
    expect(el.style.getPropertyValue("--o-bg-zoom-size")).toBe("6000px 3000px");
});
