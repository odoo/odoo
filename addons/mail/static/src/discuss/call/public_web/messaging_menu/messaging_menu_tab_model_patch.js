import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").MessagingMenuTab} */
const messagingMenuTabPatch = {
    setup() {
        super.setup(...arguments);
        this.callChannel = this.computed(
            () =>
                this.channels.find((channel) => channel.isSelfInCall) ??
                this.channels.find((channel) => channel.hasRtcSessionActive)
        );
    },
};
patch(MessagingMenuTab.prototype, messagingMenuTabPatch);
