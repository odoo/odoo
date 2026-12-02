import { MessagingMenuUIState } from "@mail/core/public_web/messaging_menu/messaging_menu_ui_state_model";

import { patch } from "@web/core/utils/patch";

const messagingMenuUIStateModelPatch = {
    selectTab(tab) {
        super.selectTab(tab);
        if (this.id === "discuss.sidebar") {
            const lastThread = tab.lastDiscussThread;
            if (
                !this.store.env.services.ui.isSmall &&
                lastThread?.channel?.primaryMessagingMenuTab?.eq(tab)
            ) {
                lastThread.setAsDiscussThread();
                return;
            }
            this.store.discuss.thread = null;
            this.store.discuss.setActiveURL(`discuss.tab_${tab.id}`);
        }
    },
    _isReadyForInitialLoad() {
        if (this.id === "discuss.sidebar") {
            // Defer until the thread has been restored from the URL/action, so a channel
            // in the URL doesn't load the default tab (chat) before settling on another
            // one.
            return this.store.discuss.hasRestoredThread;
        }
        return super._isReadyForInitialLoad();
    },
};
patch(MessagingMenuUIState.prototype, messagingMenuUIStateModelPatch);
