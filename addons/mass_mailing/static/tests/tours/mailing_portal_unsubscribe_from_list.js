import { registry } from "@web/core/registry";

/*
 * Tour: unsubscribe from a mailing done on lists (aka playing with opt-out flag
 * instead of directly blocking emails).
 */
registry.category("web_tour.tours").add("mailing_portal_unsubscribe_from_list", {
    steps: () => [
        {
            content: "Opening the link only asks for confirmation",
            trigger: ".o_mailing_portal_body:has(#button_confirm_unsubscribe) .o_mailing_portal_dynamic:contains(List1)",
        },
        {
            content: "Click on unsubscription button to unsubscribe",
            trigger: "form button#button_confirm_unsubscribe",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Confirmation unsubscribe is done",
            trigger: ".o_mailing_portal_unsubscribed .o_mailing_portal_dynamic:contains(List1)",
        },
        {
            content: "Choose 'Other' reason",
            trigger: "fieldset input[data-is-feedback]",
            run: "click",
        },
        {
            content: "Write feedback reason",
            trigger: "textarea[name='feedback']",
            run: "edit My feedback",
        },
        {
            content: "Hit Send",
            trigger: "button#button_feedback",
            run: "click",
        },
        {
            content: "Confirmation feedback is sent",
            trigger: "#o_mailing_subscription_feedback_info",
        },
        {
            content: "Now exclude me",
            trigger: "#button_blocklist_add",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Confirmation exclusion is done",
            trigger: ".o_mailing_portal_blocklisted",
        },
    ],
});

/*
 * Tour: unsubscribe from a mailing done on lists (aka playing with opt-out flag
 * instead of directly blocking emails), then play with list subscriptions and
 * blocklist addition / removal. This is mainly an extended version of the tour
 * hereabove, easing debug and splitting checks.
 */
registry.category("web_tour.tours").add("mailing_portal_unsubscribe_from_list_with_update", {
    steps: () => [
        {
            content: "Opening the link only asks for confirmation",
            trigger: ".o_mailing_portal_body:has(#button_confirm_unsubscribe) .o_mailing_portal_dynamic:contains(List1)",
        },
        {
            content: "Click on unsubscription button to unsubscribe",
            trigger: "form button#button_confirm_unsubscribe",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Confirmation unsubscribe is done",
            trigger: ".o_mailing_portal_unsubscribed .o_mailing_portal_dynamic:contains(List1)",
        },
        {
            content: "Choose 'Other' reason",
            trigger: "fieldset input[data-is-feedback]",
            run: "click",
        },
        {
            content: "Write feedback reason",
            trigger: "textarea[name='feedback']",
            run: "edit My feedback",
        },
        {
            content: "Hit Send",
            trigger: "button#button_feedback",
            run: "click",
        },
        {
            content: "Confirmation feedback is sent",
            trigger: "#o_mailing_subscription_feedback_info",
        },
        {
            content: "Manage preferences",
            trigger: ".o_mailing_portal_body a[href*='/unsubscribe?']",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "List1 is present, just opt-outed",
            trigger: ".o_mailing_portal_subscription_list:contains(List1) input:not(:checked)",
        },
        {
            content: "List3 is present, opt-outed (test starting data)",
            trigger: ".o_mailing_portal_subscription_list:contains(List3) input:not(:checked)",
        },
        {
            content: "List2 is proposed (not member -> proposal to join)",
            trigger: ".o_mailing_portal_subscription_list:contains(List2) input:not(:checked)",
        },
        {
            content: "List4 is not proposed (not member but not public)",
            trigger: "#o_mailing_subscription_form:not(:contains(List4))",
        },
        {
            content: "Now exclude me",
            trigger: "#button_blocklist_add",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Revert exclusion list",
            trigger: "#button_blocklist_remove",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Choose the mailing list 3 to come back",
            trigger: ".o_mailing_portal_subscription_list:contains(List3) input",
            run: "click",
        },
        {
            content: "Add list 2",
            trigger: ".o_mailing_portal_subscription_list:contains(List2) input",
            run: "click",
        },
        {
            content: "Update Preferences",
            trigger: "#button_subscription_update_preferences",
            run: "click",
        },
        {
            content: "Info message confirms update",
            trigger: "#o_mailing_subscription_update_info",
        },
        {
            content: "Now exclude me (again)",
            trigger: "#button_blocklist_add",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Give a reason for blocklist (first one)",
            trigger: "fieldset input.o_mailing_subscription_opt_out_reason:first",
            run: "click",
        },
        {
            content: "Hit Send",
            trigger: "button#button_feedback",
            run: "click",
        },
        {
            content: "Confirmation feedback is sent",
            trigger: "#o_mailing_subscription_feedback_info",
        },
    ],
});
