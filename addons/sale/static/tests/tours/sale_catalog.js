import { addSectionFromProductCatalog } from "@account/js/tours/tour_utils";
import { registry } from "@web/core/registry";

const productCard = '.o_kanban_record:contains("Test Product")';
const quantityInput = `${productCard} input[name=product_catalog_quantity_input]`;

registry.category("web_tour.tours").add("sale_catalog", {
    steps: () => [
        ...addSectionFromProductCatalog(),
        {
            content: "Reopen the catalog",
            trigger: "button[name=action_add_from_catalog]",
            run: "click",
        },
        {
            content: "Type a quantity on the product already in the order",
            trigger: `${quantityInput}:value(1)`,
            run: "edit 6",
        },
        {
            content: "Increase the quantity",
            trigger: `${productCard} button:has([data-icon=add])`,
            run: "click",
        },
        {
            content: "Check the typed quantity was increased",
            trigger: `${quantityInput}:value(7)`,
        },
        {
            content: "Decrease the quantity",
            trigger: `${productCard} button:has([data-icon=remove])`,
            run: "click",
        },
        {
            content: "Check the quantity was decreased",
            trigger: `${quantityInput}:value(6)`,
        },
        {
            content: "Close the catalog",
            trigger: ".o-kanban-button-back",
            run: "click",
        },
        {
            content: "Check the order line has the catalog quantity",
            trigger: "tbody tr:nth-child(2) [data-field-name=product_uom_qty]:contains(6.00)",
        },
    ],
});
