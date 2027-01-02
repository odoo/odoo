/** @odoo-module **/
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("mrp_bom_report_tour", {
    steps: () => [
        {
            content: "Wait for BoM report to load",
            trigger: ".o_mrp_bom_report_page",
            run: () => {},
        },
        {
            content: "Check the current displayed variant",
            trigger: ".o_mrp_bom_report_page h2 a:contains('[alpaca] Product Test Sync (L)')",
            run: () => {},
        },
        {
            content: "Open dropdown menu",
            trigger: ".o-autocomplete--input",
            run: "click",
        },
        {
            content: "Select the other variant",
            trigger: ".o-autocomplete--dropdown-menu.show li.o-autocomplete--dropdown-item:eq(1)",
            run: "click",
        },
        {
            content: "Ensure the second variant is displayed",
            trigger: ".o_mrp_bom_report_page h2 a:contains('[zebra] Product Test Sync (S)')",
            run: () => {},
        },
        {
            content: "Create an MO for the selected variant",
            trigger: "button.btn-primary:contains('Manufacture')",
            run: "click",
        },
        {
            content: "Verify that the MO is created for the selected variant",
            trigger:
                ".o_field_widget[name=product_id] input:value('[zebra] Product Test Sync (S)')",
        },
    ],
});
