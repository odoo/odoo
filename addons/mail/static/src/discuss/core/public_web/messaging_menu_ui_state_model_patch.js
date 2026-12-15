import { MessagingMenuUIState } from "@mail/core/public_web/messaging_menu/messaging_menu_ui_state_model";

import { patch } from "@web/core/utils/patch";

const messagingMenuUIStateModelPatch = {
    setup() {
        super.setup(...arguments);
        /** Whether opening a conversation keeps the all tab active, also after a reload. */
        this.isAllTabPicked = this.localStorage(false);
    },
    /** @override */
    get activePluginFilters() {
        const filters = super.activePluginFilters;
        const menu = this.store.messagingMenu;
        const typesFilter = menu?.allTabTypesFilter;
        if (!typesFilter || menu.allTab.notEq(this.activeTab)) {
            return filters;
        }
        return [...filters, typesFilter];
    },
    selectTab(tab, { keepThread = false } = {}) {
        this.isAllTabPicked = tab.eq(this.store.messagingMenu.allTab);
        super.selectTab(...arguments);
        if (this.id === "discuss.sidebar" && !keepThread) {
            const lastThread = tab.lastDiscussThread;
            const menu = this.store.messagingMenu;
            const isLastThreadInTab = tab.eq(menu.allTab)
                ? menu.allTabShowsChannel(lastThread?.channel)
                : lastThread?.channel?.primaryMessagingMenuTab?.eq(tab);
            if (!this.store.env.services.ui.isSmall && isLastThreadInTab) {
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
            // in the URL doesn't load the default tab before settling on another one.
            return this.store.discuss.hasRestoredThread;
        }
        return super._isReadyForInitialLoad();
    },
};
patch(MessagingMenuUIState.prototype, messagingMenuUIStateModelPatch);
