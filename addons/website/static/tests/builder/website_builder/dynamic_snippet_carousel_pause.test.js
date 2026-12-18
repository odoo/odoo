import { expect, test } from "@odoo/hoot";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels, setupWebsiteBuilder } from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("dynamic carousel pause button is hidden until the option is enabled", async () => {
    onRpc("/website/snippet/options_filters", () => [
        { id: 1, name: "Carousel Items", limit: 16, model_name: "base" },
    ]);
    onRpc("/website/snippet/filter_templates", () => [
        { key: "website.dynamic_filter_template_base_carousel_item", name: "Carousel Item" },
    ]);
    // The rendered carousel is written in the page, as the dynamic snippet
    // interaction does not run here.
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <section data-snippet="s_dynamic_snippet_carousel" data-name="Dynamic Carousel"
                class="s_dynamic_snippet_carousel s_dynamic o_dynamic_carousel_snippet"
                data-filter-id="1"
                data-template-key="website.dynamic_filter_template_base_carousel_item"
                data-number-of-records="16"
                data-carousel-interval="5000">
            <div class="container">
                <div class="row s_nb_column_fixed">
                    <section class="s_dynamic_snippet_content oe_unremovable oe_unmovable o_not_editable col">
                        <div class="dynamic_snippet_template">
                            <div id="carousel_test" class="carousel slide d-flex flex-column-reverse">
                                <button class="o_carousel_pause o_btn_reset z-2" title="Pause slides">
                                    <span class="o_carousel_pause_icon oi oi-filled p-3" data-icon="pause" role="img" aria-hidden="true"/>
                                    <span class="visually-hidden">Pause slides</span>
                                </button>
                                <div class="carousel-inner w-100 mx-auto">
                                    <div class="carousel-item active">Test Record 1</div>
                                    <div class="carousel-item">Test Record 2</div>
                                </div>
                            </div>
                        </div>
                    </section>
                </div>
            </div>
        </section>
        `,
        { loadIframeBundles: true }
    );
    await contains(":iframe .s_dynamic_snippet_carousel").click();
    await waitSidebarUpdated();
    expect(":iframe .o_carousel_pause").toHaveCount(1);
    expect(":iframe .o_carousel_pause").not.toBeVisible();

    await contains("[data-label='Pause Button'] [data-class-action='o_carousel_pause_btn_visible'] input").click();
    expect(":iframe .s_dynamic_snippet_carousel").toHaveClass("o_carousel_pause_btn_visible");
    expect(":iframe .o_carousel_pause").toBeVisible();

    await contains("[data-label='Pause Button'] [data-class-action='o_carousel_pause_btn_visible'] input").click();
    expect(":iframe .s_dynamic_snippet_carousel").not.toHaveClass("o_carousel_pause_btn_visible");
    expect(":iframe .o_carousel_pause").not.toBeVisible();
});
