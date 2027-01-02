import { MessagingMenu } from "@mail/core/public_web/messaging_menu/messaging_menu";
import { SearchStatePlugin } from "@mail/utils/common/search_state_plugin";

import { computed, providePlugins, signal, useEffect, usePlugin } from "@odoo/owl";

import { CheckboxItem } from "@web/core/dropdown/checkbox_item";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { patch } from "@web/core/utils/patch";
import { computedShallowEqual } from "@mail/utils/common/signal";

MessagingMenu.components = { ...MessagingMenu.components, CheckboxItem };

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
        /** Sections showing all their channels, until they are folded. */
        this.expandedChannelSectionIds = signal([]);
        /** The channels grouped by section, with what each section displays. */
        this.channelSections = computed(() => {
            const tab = this.state().activeTab;
            const channels = this.channels();
            if (!tab.getChannelSection) {
                return [{ id: "", channels, visibleChannels: channels }];
            }
            const isUnfiltered =
                !this.state().selectedFilter &&
                !this.state().activePluginFilters.length &&
                !this.state().searchTerm;
            const sectionById = new Map();
            for (const channel of channels) {
                const section = tab.getChannelSection(channel);
                if (!sectionById.has(section.id)) {
                    sectionById.set(section.id, { ...section, channels: [] });
                }
                sectionById.get(section.id).channels.push(channel);
            }
            const sections = [...sectionById.values()];
            for (const section of sections) {
                section.isFoldable = Boolean(section.isFoldable && isUnfiltered);
                section.isFolded =
                    section.isFoldable && tab.foldedChannelSectionIds.includes(section.id);
                section.showTitle = sections.length > 1 || section.isFoldable;
                const limit =
                    isUnfiltered && !this.expandedChannelSectionIds().includes(section.id)
                        ? section.limit
                        : undefined;
                section.visibleChannels = section.isFolded ? [] : section.channels.slice(0, limit);
            }
            return sections;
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
            const isChannelTab = this.state().activeTab.recordType === "discuss.channel";
            this.channelSearch.searchTerm.set(isChannelTab ? this.state().searchTerm : "");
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
    get isAllTab() {
        return this.activeTab().eq(this.store.messagingMenu.allTab);
    },
    get allTabTypeFilterTitle() {
        return this.store.messagingMenu.allTabHiddenChannelTypes.length
            ? _t("Channel types (filters active)")
            : _t("Channel types");
    },
    /** @override */
    get showNotificationHubExtras() {
        return super.showNotificationHubExtras || (this.isAllTab && !this.state().searchTerm);
    },
    /** @param {{ id: string }} type */
    isAllTabTypeShown(type) {
        return !this.store.messagingMenu.allTabHiddenChannelTypes.includes(type.id);
    },
    /** @param {{ id: string, channels: import("models").DiscussChannel[], visibleChannels: import("models").DiscussChannel[] }} section */
    getShowMoreChannelsText(section) {
        return _t("Show %(count)s more", {
            count: section.channels.length - section.visibleChannels.length,
        });
    },
    /** @param {{ id: string }} section */
    showAllChannelsOfSection(section) {
        this.expandedChannelSectionIds.set([...this.expandedChannelSectionIds(), section.id]);
    },
    /** @param {{ id: string }} section */
    toggleChannelSectionFolded(section) {
        const tab = this.state().activeTab;
        const foldedIds = tab.foldedChannelSectionIds;
        tab.foldedChannelSectionIds = foldedIds.includes(section.id)
            ? foldedIds.filter((id) => id !== section.id)
            : [...foldedIds, section.id];
        this.expandedChannelSectionIds.set(
            this.expandedChannelSectionIds().filter((id) => id !== section.id)
        );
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
        if (this.isAllTab) {
            this.state().isAllTabPicked = true;
        }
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
