import { MessagingMenu } from "@mail/core/public_web/messaging_menu/messaging_menu";
import { SearchStatePlugin } from "@mail/utils/common/search_state_plugin";

import { computed, providePlugins, useEffect, usePlugin } from "@odoo/owl";

import { normalize } from "@web/core/l10n/utils";
import { patch } from "@web/core/utils/patch";
import { computedShallowEqual } from "@mail/utils/common/signal";

/** @type {MessagingMenu} */
const messagingMenuPatch = {
    setup() {
        super.setup(...arguments);
        this.filteredChannels = computedShallowEqual(() => {
            const filters = [...this.state().activePluginFilters];
            if (this.state().selectedFilter) {
                filters.push(this.state().selectedFilter);
            }
            const channels = this.state().activeTab.channels.filter((c) =>
                filters.every((f) => !f.includesChannel || f.includesChannel(c))
            );
            return this.state().activeTab.getSortedChannels(this.state().selectedFilter, channels);
        });
        this.channels = computed(() => {
            if (this.state().searchTerm) {
                return this.channelSearch.results();
            }
            return this.filteredChannels();
        });
        providePlugins([SearchStatePlugin], {
            fetch: (searchTerm) =>
                this.state().activeTab.loadMore({
                    filter: this.state().selectedFilter,
                    pluginFilters: this.state().activePluginFilters,
                    searchTerm,
                }),
            filter: (term) =>
                this.filteredChannels().filter((c) =>
                    normalize(c.displayName).includes(normalize(term))
                ),
            deps: () => [this.filteredChannels()],
        });
        this.channelSearch = usePlugin(SearchStatePlugin);
        useEffect(() => {
            if (this.state().activeTab.recordType === "discuss.channel") {
                this.channelSearch.searchTerm.set(this.state().searchTerm);
            }
        });
        // Bound once so `onClickChannel` is a stable (static prop) handler.
        this.onClickChannel = this.onClickChannel.bind(this);
    },
    get isEmpty() {
        return super.isEmpty && !this.channels().length;
    },
    rowKeys() {
        return [...super.rowKeys(), ...this.channels().map((c) => c.localId)];
    },
    /** @override */
    getListDomain() {
        const domain = super.getListDomain();
        if (domain.searchTerm && this.state().activeTab.recordType === "discuss.channel") {
            domain.searchResults = this.channels();
        }
        return domain;
    },
    /** @param {import("models").DiscussChannel} channel */
    async onClickChannel(channel) {
        this.onOpenConversation();
        this.channelToOpen = channel;
        const prefetchingOrTimeout = channel.thread?.prefetchingOrTimeout;
        if (prefetchingOrTimeout) {
            // Wait for the prefetch, so the thread shows already loaded instead of
            // rendering once empty and again once it resolves.
            const activeTab = this.state().activeTab;
            await prefetchingOrTimeout;
            if (this.channelToOpen !== channel || this.state().activeTab !== activeTab) {
                return;
            }
        }
        channel.open({ focus: true, fromMessagingMenu: true, bypassCompact: true });
        this.props.close?.();
    },
};
patch(MessagingMenu.prototype, messagingMenuPatch);
