import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("load_more_tour", {
    steps: () => [
        {
            trigger: "#chatterRoot:shadow .o-mail-Thread .o-mail-Message-body:text(Test Message 30)",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Thread button:contains(Load More)",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Thread:not(:has(button:contains(Load More)))",
            run() {
                // only the messages around the viewport are rendered
                document.scrollingElement.scrollTop = document.scrollingElement.scrollHeight;
            },
        },
        {
            // the 31st message, older than the 30 loaded first
            trigger:
                "#chatterRoot:shadow .o-mail-Thread [data-item-id]:has(.o-mail-Message-body:text(Test Message 1)) ~ [data-item-id] .o-mail-Message",
        },
    ],
});
