import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_variant_popup_qty_free", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Color Product"),
            {
                content: "Click on Inventory",
                trigger: 'button.accordion-header:contains("Inventory")',
                run: "click",
            },
            {
                content: "Check the variant's qty",
                trigger:
                    'div:not(:has(div)):contains("available,"):has(span.fw-bolder:contains("0"):not(:contains("50")))',
            },
            Dialog.confirm("Add"),
        ].flat(),
});
