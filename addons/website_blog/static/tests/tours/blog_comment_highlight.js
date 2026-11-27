import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("blog_comment_highlight", {
    steps: () => [
        {
            content: "The comment of the link is loaded and highlighted without scrolling",
            trigger: "#chatterRoot:shadow .o-mail-Message.o-highlighted:has(:text(Test Comment))",
        },
        {
            content: "The comments replaced the skeleton",
            trigger: ".o_portal_chatter:not(:has(.o_portal_chatter_skeleton))",
        },
    ],
});
