import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("portal_discuss_home_link_tour", {
    steps: () => [
        {
            content: "Open Discuss from the portal home",
            trigger: ".o_portal_my_home .o_portal_index_card:not(.d-none) a[href='/my/conversations']",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Go back to the portal from the link before the tabs",
            trigger:
                ".o-mail-MessagingMenu-navbar > a.o-portal_discuss-MessagingMenu-home:first-child[title='My Account']",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Back on the portal home",
            trigger: ".o_portal_my_home .o_portal_index_card a[href='/my/conversations']",
        },
    ],
});
