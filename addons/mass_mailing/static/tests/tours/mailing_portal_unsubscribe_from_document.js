import { registry } from "@web/core/registry";

/*
 * Tour: unsubscribe from a mailing done on documents (aka not on contacts or
 * mailing lists), which adds its email in the blocklist.
 */
registry.category("web_tour.tours").add('mailing_portal_unsubscribe_from_document', {
    steps: () => [
        {
            content: "Opening the link only asks for confirmation",
            trigger: ".o_mailing_portal_body:has(#button_confirm_unsubscribe):not(:has(.o_mailing_portal_dynamic))",
        }, {
            content: "Click on unsubscription button to unsubscribe",
            trigger: "form button#button_confirm_unsubscribe",
            run: "click",
            expectUnloadPage: true,
        }, {
            content: "Email is blocklisted, feedback cannot be sent without reason",
            trigger: ".o_mailing_portal_blocklisted button#button_feedback:disabled",
        }, {
            content: "Choose a reason without feedback",
            trigger: "fieldset input.o_mailing_subscription_opt_out_reason:not([data-is-feedback]):first",
            run: "click",
        }, {
            content: "Feedback can be sent without details",
            trigger: "#o_mailing_subscription_feedback:has(textarea:not(:visible)) button#button_feedback:enabled",
        }, {
            content: "Choose 'Other' reason",
            trigger: "fieldset input[data-is-feedback]",
            run: "click",
        }, {
            content: "Write feedback reason",
            trigger: "textarea[name='feedback']",
            run: "edit My feedback",
        }, {
            content: "Hit Send",
            trigger: "button#button_feedback",
            run: "click",
        }, {
            content: "Confirmation feedback is sent",
            trigger: "#o_mailing_subscription_feedback_info",
        }, {
            content: "Revert exclusion list",
            trigger: "#button_blocklist_remove",
            run: "click",
            expectUnloadPage: true,
        }, {
            content: "Confirmation exclusion list is removed",
            trigger: "#o_mailing_subscription_form",
        }, {
            content: "Now exclude me (again)",
            trigger: "#button_blocklist_add",
            run: "click",
            expectUnloadPage: true,
        }, {
            content: "Confirmation exclusion is done",
            trigger: ".o_mailing_portal_blocklisted",
        },
    ],
});
