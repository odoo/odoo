import { MessagingMenu } from "@mail/core/public_web/messaging_menu/messaging_menu";

import { useEffect } from "@odoo/owl";

import { memoize } from "@web/core/utils/functions";
import { patch } from "@web/core/utils/patch";

/** @type {MessagingMenu} */
const messagingMenuPatch = {
    setup() {
        super.setup(...arguments);
        const ensureLookingForHelpBusSubscription = memoize(() => {
            this.env.services.bus_service.addChannel("im_livechat.looking_for_help");
        });
        // The empty tab only invites to join a live chat channel when none is joined yet.
        const ensureLivechatChannelsFetched = memoize(() => this.store.livechatChannels?.fetch());
        useEffect(() => {
            if (this.state().activeTab.eq(this.store.messagingMenu.livechatTab)) {
                ensureLookingForHelpBusSubscription();
                if (this.store.has_access_livechat) {
                    ensureLivechatChannelsFetched();
                }
            }
        });
    },
};
patch(MessagingMenu.prototype, messagingMenuPatch);
