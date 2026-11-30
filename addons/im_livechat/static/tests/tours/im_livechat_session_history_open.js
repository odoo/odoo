import { StorePlugin } from "@mail/core/common/store_plugin";
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";

let firstChannelId;
registry.category("web_tour.tours").add("im_livechat_session_history_open", {
    steps: () => [
        {
            trigger: ".o_switch_view[data-tooltip='List']",
            async run() {
                const { pluginManager } = odoo.__WOWL_DEBUG__.root.__owl__;
                const bus = pluginManager.getPlugin(StorePlugin).store.bus;
                patch(bus, {
                    addChannel(channel) {
                        document.body.classList.add(`o-bus-channel-${channel}`);
                        return super.addChannel(...arguments);
                    },
                    deleteChannel(channel) {
                        document.body.classList.remove(`o-bus-channel-${channel}`);
                        return super.deleteChannel(...arguments);
                    },
                });
                this.anchor.click();
            },
        },
        {
            trigger: ".o_data_cell:contains('test 2')",
            run: "click",
        },
        {
            trigger: ".o-mail-Message-content:contains('Test Channel 2 Msg')",
            async run({ waitFor }) {
                firstChannelId =
                    odoo.__WOWL_DEBUG__.root.env.services.action.currentController.state.resId;
                await waitFor(`body.o-bus-channel-discuss\\.channel_${firstChannelId}`, {
                    timeout: 3000,
                });
            },
        },
        {
            trigger: "[data-icon='arrow_forward_ios']",
            run: "click",
        },
        {
            trigger: ".o-mail-Message-content:contains('Test Channel 1 Msg')",
            async run({ waitFor }) {
                await waitFor(`body:not(.o-bus-channel-discuss\\.channel_${firstChannelId})`, {
                    timeout: 3000,
                });
                const channelId =
                    odoo.__WOWL_DEBUG__.root.env.services.action.currentController.state.resId;
                await waitFor(`body.o-bus-channel-discuss\\.channel_${channelId}`, {
                    timeout: 3000,
                });
            },
        },
    ],
});
