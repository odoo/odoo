import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("portal_discuss_open_conversation_tour", {
    steps: () => [
        {
            trigger: ".o-mail-DiscussContent-header [title='Channel 1']",
        },
    ],
});
