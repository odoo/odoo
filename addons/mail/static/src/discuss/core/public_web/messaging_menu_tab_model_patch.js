import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";
import { compareChannels } from "@mail/discuss/core/public_web/meeting_compare";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

/** Local storage key of `DiscussChannel.draftPreview`. */
const DRAFT_PREVIEW_KEY = /^discuss\.channel,(\d+):draftPreview$/;

/** @type {import("models").MessagingMenuTab} */
const messagingMenuTabPatch = {
    setup() {
        super.setup(...arguments);
        this.channels = fields.Many("discuss.channel", { inverse: "messagingMenuTabs" });
        this.channelsWithCounter = fields.Many("discuss.channel", {
            inverse: "messagingMenuTabsWithCounter",
        });
        /**
         * Determines if a channel should be included in this tab. Centralizes membership
         * logic to avoid scattering it across tab definitions and channel model patches.
         * The server-side equivalent is resolved from `id` python side (see
         * `DiscussMessagingMenuController._get_menu_tab_domain`).
         *
         * @type {(channel: import("models").DiscussChannel) => boolean}
         */
        this.includesChannel = () => false;
        /**
         * Comparator ordering the channels of this tab, unless the active filter brings its own.
         *
         * @type {(c1: import("models").DiscussChannel, c2: import("models").DiscussChannel) => number}
         */
        this.compareChannels = undefined;
        /**
         * Section of a channel of this tab. When the listed channels belong to several
         * sections, the title of each section is shown above its first channel, so the
         * comparator should keep the channels of a section together. Without a filter or a
         * search, a foldable section always shows its title, and a section with a `limit`
         * lists that many channels before a button showing the others.
         *
         * @type {((channel: import("models").DiscussChannel) => {
         *   id: string,
         *   title: string,
         *   isFoldable?: boolean,
         *   limit?: number,
         * })|undefined}
         */
        this.getChannelSection = undefined;
        /** @type {string[]} */
        this.foldedChannelSectionIds = this.localStorage([]);
        /** Last thread opened in Discuss from this tab, re-opened when the tab is selected again. */
        this.lastDiscussThread = fields.One("mail.thread");
    },

    /**
     * @param {import("models").MessagingMenuTabFilter} [filter]
     * @param {import("models").DiscussChannel[]} [channels]
     */
    getSortedChannels(filter, channels = this.channels) {
        return [...channels].sort(
            filter?.compareChannels ?? this.compareChannels ?? compareChannels
        );
    },

    /** @override */
    get counterFilter() {
        const menu = this.store.messagingMenu;
        return menu?.allTab?.eq(this) ? menu.allTabTypesFilter : super.counterFilter;
    },

    /** @override */
    canMarkAllAsRead(domain) {
        return this.recordType === "discuss.channel" || super.canMarkAllAsRead(domain);
    },

    /** @override */
    hasUnread(domain) {
        if (this.recordType !== "discuss.channel") {
            return super.hasUnread(domain);
        }
        // Counted channels not loaded yet may be listed, whatever the filters.
        if (!domain.searchResults && this._getUnloadedCounterIds().length) {
            return true;
        }
        return this._getLoadedChannels(domain).some(
            (channel) => channel.isUnread || channel.needactionCounter > 0
        );
    },

    /** @override */
    async markAllAsRead(domain) {
        if (this.recordType !== "discuss.channel") {
            return super.markAllAsRead(domain);
        }
        domain ??= this.getCounterDomain();
        const { filters, searchResults } = domain;
        const loadedChannels = this._getLoadedChannels(domain);
        const filterIds = filters.map((f) => f.id);
        const params = {
            tab_id: this.id,
            filter_ids: filterIds,
            channel_ids: searchResults?.map((channel) => channel.id),
        };
        const promises = [
            this.store.fetchStoreData(
                "/mail/messaging_menu/discuss.channel/mark_all_as_read",
                params,
                { requestData: true }
            ),
        ];
        if (this.store.self_user?.share === false) {
            promises.push(
                this.store.fetchStoreData(
                    "/mail/messaging_menu/discuss.channel/set_needaction_done",
                    params,
                    { requestData: true }
                )
            );
        }
        const [unreadResult, needactionResult] = await Promise.all(promises);
        for (const channel of loadedChannels) {
            channel.markedAsUnread = false;
        }
        const needactionChannels = needactionResult?.channels ?? [];
        // The bus only updates what is loaded: not the counted channels nor their needactions.
        const readChannelIds = new Set(
            [...unreadResult.channels, ...needactionChannels].map((channel) => channel.id)
        );
        for (const tab of this.store.messagingMenu.allTabs) {
            if (tab.recordType === "discuss.channel") {
                tab.init_counter_ids = tab.init_counter_ids.filter((id) => !readChannelIds.has(id));
            }
        }
        if (searchResults) {
            return;
        }
        // Unread lists within the marked filters are now empty and fully loaded.
        for (const [key, loader] of this.loaderByFilterKey) {
            const keyFilterIds = key.split("__");
            if (
                filterIds.every((filterId) => keyFilterIds.includes(filterId)) &&
                keyFilterIds.some((filterId) => filterId.endsWith("_unread"))
            ) {
                loader.markFullyLoaded();
            }
        }
    },

    /** @override */
    _computeCounter() {
        if (this.recordType !== "discuss.channel") {
            return super._computeCounter();
        }
        return (
            this.channelsWithCounter.length +
            this._getUnloadedCounterIds().length +
            this.extraCounter
        );
    },

    /**
     * Loaded channels of the part of this tab in `domain`.
     *
     * @param {import("@mail/core/public_web/messaging_menu/messaging_menu_tab_model").MessagingMenuTabDomain} domain
     * @returns {import("models").DiscussChannel[]}
     */
    _getLoadedChannels({ filters, searchResults }) {
        return (
            searchResults ??
            this.channels.filter((channel) =>
                filters.every((f) => !f.includesChannel || f.includesChannel(channel))
            )
        );
    },

    /** Ids of the counted channels that are not loaded yet. */
    _getUnloadedCounterIds() {
        return this.init_counter_ids.filter((id) => {
            const channel = this.store["discuss.channel"].get(id);
            return !channel || channel.fetchChannelInfoState !== "fetched";
        });
    },

    /** @override */
    _computeLoadMoreExcludeIds() {
        if (this.recordType !== "discuss.channel") {
            return super._computeLoadMoreExcludeIds();
        }
        // Exclude channels whose last message is known or loaded by Discuss.
        return this.channels
            .filter(
                (c) =>
                    c.last_message_fetched ||
                    c.thread.eq(this.store.discuss.thread) ||
                    c.thread.isLoaded
            )
            .map((c) => c.id);
    },

    /** @override */
    _fetchPage(filterIds, params) {
        if (this.recordType !== "discuss.channel") {
            return super._fetchPage(...arguments);
        }
        // Drafts only live in this browser: the server needs their ids to load them first.
        const draftIds = [];
        for (let i = 0; i < localStorage.length; i++) {
            const id = localStorage.key(i).match(DRAFT_PREVIEW_KEY)?.[1];
            if (id) {
                draftIds.push(Number(id));
            }
        }
        return super._fetchPage(filterIds, { ...params, draft_ids: draftIds });
    },
};
patch(MessagingMenuTab.prototype, messagingMenuTabPatch);
