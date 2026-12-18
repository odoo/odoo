import { clickOnSave, waitForEditMode } from "@website/js/tours/tour_utils";
import { registry } from "@web/core/registry";

const parentColumn =
    ":iframe .s_mega_menu_odoo_menu .s_product_categories"
    + ":has(a[name='category_heading']:contains(Tour Parent))";

registry.category("web_tour.tours").add("mega_menu_product_categories", {
    steps: () => [
        waitForEditMode,
        {
            content: "Open the mega menu",
            trigger: ":iframe .top_menu a.o_mega_menu_toggle:contains(Shop by Category)",
            run: "click",
        },
        {
            content: "Rename a child category in the column of its parent",
            trigger: `${parentColumn} [data-oe-field='name']:contains(Tour Child)`,
            run: "editor Renamed Child",
        },
        ...clickOnSave(),
    ],
});
