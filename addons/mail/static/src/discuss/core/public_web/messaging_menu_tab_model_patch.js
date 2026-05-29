import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";
import { compareChannels } from "@mail/discuss/core/public_web/meeting_compare";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

/** Local storage key of `DiscussChannel.draftPreview`. */
const DRAFT_PREVIEW_KEY = /^discuss\.channel,(\d+):draftPreview$/;

/** Drafts only live in this browser: the server needs their ids to load them first. */
export function getDraftChannelIds() {
    const draftIds = [];
    for (let i = 0; i < localStorage.length; i++) {
        const id = localStorage.key(i).match(DRAFT_PREVIEW_KEY)?.[1];
        if (id) {
            draftIds.push(Number(id));
        }
    }
    return draftIds;
}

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
    _computeCounter() {
        if (this.recordType !== "discuss.channel") {
            return super._computeCounter();
        }
        const unloadedUnreadCount = this.init_counter_ids.filter((id) => {
            const channel = this.store["discuss.channel"].get(id);
            return !channel || channel.fetchChannelInfoState !== "fetched";
        }).length;
        return this.channelsWithCounter.length + unloadedUnreadCount + this.extraCounter;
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
    async _fetchPage(filterIds, params) {
        if (this.recordType !== "discuss.channel") {
            return super._fetchPage(...arguments);
        }
        const prefetch = this.store.messagingMenu.channelTabPrefetch;
        if (prefetch && !params.search_term) {
            this.store.messagingMenu.channelTabPrefetch = undefined;
            const page = await prefetch;
            if (page?.tab_id === this.id && String(page.filterIds) === String(filterIds)) {
                return page.channels;
            }
        }
        return super._fetchPage(filterIds, { ...params, draft_ids: getDraftChannelIds() });
    },
};
patch(MessagingMenuTab.prototype, messagingMenuTabPatch);
