import { registry } from "@web/core/registry";

/*
 * Tour: use 'my' portal page of mailing to manage mailing lists subscription
 * as well as manage blocklist (add / remove my own email from block list).
 */
registry.category("web_tour.tours").add("mailing_portal_unsubscribe_from_my", {
    steps: () => [
        {
            content: "List1 is present, opt-in member",
            trigger: ".o_mailing_portal_subscription_list:contains(List1) input:checked",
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
            content: "Private lists are not displayed, being member (List5, List6) or not (List4)",
            trigger:
                "#o_mailing_subscription_form:not(:contains(List4)):not(:contains(List5)):not(:contains(List6))",
        },
        {
            content: "List3: come back (choose to opt-in instead of opt-out)",
            trigger: ".o_mailing_portal_subscription_list:contains(List3) input",
            run: "click",
        },
        {
            content: "Something changed, it can be applied",
            trigger: "button#button_subscription_update_preferences:enabled",
        },
        {
            content: "List3: change my mind",
            trigger: ".o_mailing_portal_subscription_list:contains(List3) input",
            run: "click",
        },
        {
            content: "Nothing to apply anymore",
            trigger: "button#button_subscription_update_preferences:disabled",
        },
        {
            content: "List3: come back",
            trigger: ".o_mailing_portal_subscription_list:contains(List3) input",
            run: "click",
        },
        {
            content: "List2: join (opt-in, not already member)",
            trigger: ".o_mailing_portal_subscription_list:contains(List2) input",
            run: "click",
        },
        {
            content: "List1: opt-out",
            trigger: ".o_mailing_portal_subscription_list:contains(List1) input",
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
            content: "Nothing left to apply",
            trigger: "button#button_subscription_update_preferences:disabled",
        },
        {
            content: "Now exclude me",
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
