import { Thread } from "@mail/core/common/thread_model";

import { patch } from "@web/core/utils/patch";

import "@mail/core/public_web/thread_model_patch";

/** @type {import("models").Thread} */
const threadPatch = {
    get isEmpty() {
        return !this.channel?.from_message_id && super.isEmpty;
    },
    setAsDiscussThread() {
        if (this.channel && !this.channel?.self_member_id?.is_pinned) {
            this.channel.isLocallyPinned = true;
        }
        super.setAsDiscussThread(...arguments);
        const menu = this.store.messagingMenu;
        const sidebarState = this.store.discuss.sidebarState;
        const keepsAllTab =
            sidebarState.isAllTabPicked &&
            sidebarState.activeTab?.eq(menu.allTab) &&
            menu.allTabShowsChannel(this.channel);
        if (sidebarState.activeTab?.notEq(menu.bookmarkTab) && !keepsAllTab) {
            const fallback = this.store.inPublicPage ? menu.channelTab : menu.chatTab;
            sidebarState.activeTab = this.channel?.primaryMessagingMenuTab ?? fallback;
        }
        if (keepsAllTab || this.channel?.primaryMessagingMenuTab?.eq(sidebarState.activeTab)) {
            sidebarState.activeTab.lastDiscussThread = this;
        }
    },
};
patch(Thread.prototype, threadPatch);
