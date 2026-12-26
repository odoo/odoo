import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_get_all_rates", {
    steps: () => [
        {
            trigger: 'button[name="action_open_delivery_wizard"]',
            run: "click",
        },
        {
            trigger: '.modal div[name="carrier_id"] input',
            content: "Open the delivery methods",
            run: "click",
        },
        {
            trigger: '.o-autocomplete--dropdown-menu a:contains("Normal Delivery Charges")',
            content: "Select a delivery method",
            run: "click",
        },
        {
            trigger: '.modal button[name="get_all_rates"]',
            content: "Load the rates of all delivery methods",
            run: "click",
        },
        {
            trigger: '.modal:not(:has(button[name="get_all_rates"]))',
            content: "Check that the rates are loaded",
        },
        {
            trigger:
                '.o-autocomplete--dropdown-menu a:contains("Delivery by Weight")'
                + ':has(span[name="carrier_rate"]:contains("10.00"))',
            content: "Check that the delivery methods open, with their rates",
        },
        {
            trigger: '.modal div[name="total_weight"] input',
            content: "Change the total weight",
            run: "edit 15 && press Tab",
        },
        {
            trigger: '.modal button[name="get_all_rates"]',
            content: "Load the rates again, for the new weight",
            run: "click",
        },
        {
            trigger:
                '.o-autocomplete--dropdown-menu a:contains("Delivery by Weight")'
                + ':has(span[name="carrier_rate"]:contains("30.00"))',
            content: "Select the delivery method next to its rate for the new weight",
            run: "click",
        },
        {
            trigger: '.modal button[name="button_confirm"]',
            content: "Add the delivery line",
            run: "click",
        },
        {
            trigger: "body:not(:has(.modal))",
            content: "Wait for the delivery wizard to close",
        },
        {
            trigger: ".o_form_saved",
            content: "Wait for the save request to complete",
        },
    ],
});
