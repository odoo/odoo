import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("website_sale.update_billing_shipping_address", {
    steps: () => [
        {
            content: "Edit the address used for both delivery and billing",
            trigger: "a.js_edit_address",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Empty the phone field",
            trigger: 'input[name="phone"]',
            run: "clear",
        },
        {
            content: "Save address",
            trigger: "a[name='website_sale_main_button']",
            run: "click",
        },
        {
            content: "Check that the phone is required",
            trigger: 'input[name="phone"]:invalid',
        },
    ],
});
