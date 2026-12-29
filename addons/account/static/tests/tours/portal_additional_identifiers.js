import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("account.portal_additional_identifiers", {
    steps: () => [
        {
            content: "Open the 'Add identifier' dropdown",
            trigger: ".o_add_identifier_dropdown button",
            run: "click",
        },
        {
            content: "Add the PPSN identifier",
            trigger: ".o_add_identifier_item[data-identifier-key='IE_PPSN']",
            run: "click",
        },
        {
            content: "The PPSN input is revealed and can be filled",
            trigger: "#o_additional_identifier_IE_PPSN:visible",
            run: "edit 6433435OA",
        },
        {
            content: "Remove the PPSN identifier",
            trigger: ".o_additional_identifier_field[data-identifier-key='IE_PPSN'] .o_remove_identifier",
            run: "click",
        },
        {
            content: "The PPSN input is hidden again after removal",
            trigger: ".o_additional_identifiers_portal:not(:has(#o_additional_identifier_IE_PPSN:visible))",
        },
        {
            content: "Re-open the dropdown",
            trigger: ".o_add_identifier_dropdown button",
            run: "click",
        },
        {
            content: "The PPSN identifier is offered again",
            trigger: ".o_add_identifier_item[data-identifier-key='IE_PPSN']:visible",
        },
    ],
});
