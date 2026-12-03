import { StorePlugin } from "@mail/core/common/store_plugin";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("discuss_channel_call_public_tour.js", {
    steps: () => [
        {
            content: "Close the microphone permission dialog",
            trigger: ".o_dialog .modal-header .btn-close",
            run: "click",
        },
        {
            content: "The call does not start on the welcome page",
            trigger: ".o-mail-WelcomePage",
            async run() {
                await new Promise((r) => setTimeout(r, 250));
                const { pluginManager } = odoo.__WOWL_DEBUG__.root.__owl__;
                const rtc = pluginManager.getPlugin(StorePlugin)?.store.rtc;
                if (rtc?.selfSession || rtc?.hasPendingRequest) {
                    console.error("The call should not have started.");
                }
            },
        },
        {
            content: "Fill in guest name",
            trigger: "input[name='guest_name']",
            run: "edit Jordan Lee",
        },
        {
            content: "Click join",
            trigger: "button[title='Join Channel']",
            run: "click",
        },
        {
            content: "Check that the call has started",
            trigger: ".o-discuss-Call",
        },
        {
            content: "Check that current user is in call ('disconnect' button visible)",
            trigger: "button[title='Disconnect']",
        },
        {
            content: "Reload the page from the call",
            trigger: ".o-discuss-Call",
            expectUnloadPage: true,
            run() {
                window.location.reload();
            },
        },
        {
            content: "Guest name should stay prefilled after reload",
            trigger: "input[name='guest_name']:value('Jordan Lee')",
        },
    ],
});
