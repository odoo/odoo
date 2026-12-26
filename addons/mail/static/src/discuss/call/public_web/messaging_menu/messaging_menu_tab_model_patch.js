import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").MessagingMenuTab} */
const messagingMenuTabPatch = {
    setup() {
        super.setup(...arguments);
        this.callChannel = this.computed(() => {
            const filter = this.counterFilter;
            const channels = filter?.includesChannel
                ? this.channels.filter((channel) => filter.includesChannel(channel))
                : this.channels;
            return (
                channels.find((channel) => channel.isSelfInCall) ??
                channels.find((channel) => channel.hasRtcSessionActive)
            );
        });
    },
};
patch(MessagingMenuTab.prototype, messagingMenuTabPatch);
