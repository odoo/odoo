import { expect, test } from "@odoo/hoot";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("The section title should be set to 'Top' by default when the 'Category List' snippet is dropped", async () => {
    onRpc("/website/snippet/options_filters", () => [
        { id: 1, name: "Categories", limit: 16, model_name: "product.public.category" },
    ]);
    onRpc("/website/snippet/filter_templates", () => []);
    onRpc("product.public.category", "get_available_snippet_categories", () => []);
    await setupWebsiteBuilderWithSnippet("s_dynamic_snippet_category_list");
    await contains(":iframe .s_dynamic_snippet_category").click();
    expect("[data-label='Section Title'] button[aria-label='Top']").toHaveClass("active");
});
