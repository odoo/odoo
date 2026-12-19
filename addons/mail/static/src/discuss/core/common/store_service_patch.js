import { Store } from "@mail/core/common/store_plugin";
import { fields } from "@mail/model/misc";
import { compareDatetime } from "@mail/utils/common/misc";

import { localeCompare } from "@web/core/l10n/utils";
import { patch } from "@web/core/utils/patch";

/** @import { AwaitChatHubInit } from "@mail/core/common/chat_hub_model" */

/** @type {import("models").Store} */
const storeServicePatch = {
    /** @override */
    setup() {
        super.setup();
        /** @type {string|undefined} */
        this.companyName = undefined;
        /** @type {Map<number, Promise<DiscussChannel|void>>} */
        this.fetchChannelPromiseByChannelId = new Map();
        /** @type {boolean|undefined} whether some channels are unpinned (hidden from the sidebar) */
        this.has_hidden_channels = undefined;
        /** @type {boolean|undefined} */
        this.isChannelTokenSecret = undefined;
        /** @type {boolean|undefined} */
        this.is_welcome_page_displayed = undefined;
        /**
         * Defines channel types that have the message seen indicator/info feature.
         * @see `discuss.channel`._types_allowing_seen_infos()
         *
         * @type {string[]}
         */
        this.channel_types_with_seen_infos = [];
        /** @type {string[]} */
        this.channel_types_with_tab = [];
        /** Types with a tab at init, or of a channel pinned since. */
        this.channelTypesWithTab = this.computed(
            () =>
                new Set([
                    ...this.channel_types_with_tab,
                    ...this.pinnedChannels.map((channel) => channel.channel_type),
                ])
        );
        /** ⚠️ {@link AwaitChatHubInit} */
        this.displayedChannels = fields.Many("discuss.channel", {
            inverse: "storeAsDisplayedChannels",
        });
        this.favoriteChannels = fields.Many("discuss.channel", {
            inverse: "storeAsFavoriteChannels",
        });
        this.pinnedChannels = fields.Many("discuss.channel", {
            inverse: "storeAsPinnedChannels",
        });
    },
    /**
     * @param {Object} param0
     * @param {string} param0.default_display_mode
     * @param {number[]} param0.users_to
     * @param {string} param0.name
     * @returns {Promise<import("models").DiscussChannel>}
     */
    async createGroupChat({ default_display_mode, users_to, name }) {
        const { channel } = await this.fetchStoreData(
            "/discuss/create_group",
            { default_display_mode, users_to, name },
            { requestData: true }
        );
        channel.open({ focus: true });
        return channel;
    },
    /**
     * @param {number} channelId
     * @param {{ with_last_message?: boolean }} [options]
     */
    async fetchChannel(channelId, { with_last_message = false } = {}) {
        const fetchParam = this.fetchParams.find(([name]) => name === "discuss.channel");
        if (fetchParam) {
            const [, params, dataRequest] = fetchParam;
            params.ids.push(channelId);
            if (with_last_message) {
                params.with_last_message = true;
            }
            await dataRequest._resultResolvers.promise;
        } else {
            await this.fetchStoreData("discuss.channel", {
                ids: [channelId],
                with_last_message: with_last_message,
            });
        }
    },
    /**
     * List of known partner ids with a direct chat, ordered
     * by most recent interest (1st item being the most recent)
     *
     * @returns {number[]}
     */
    getRecentChatPartnerIds() {
        return [...this["discuss.channel"].records.values()]
            .filter(
                (channel) => channel?.channel_type === "chat" && channel.correspondent?.partner_id
            )
            .sort((a, b) => compareDatetime(b.lastInterestDt, a.lastInterestDt) || b.id - a.id)
            .map((channel) => channel.correspondent.partner_id.id);
    },
    /**
     * @param {import("models").ChannelMember} m1
     * @param {import("models").ChannelMember} m2
     */
    sortMembers(m1, m2) {
        return localeCompare(m1.name, m2.name) || m1.id - m2.id;
    },
    /** @override */
    sortPartnerSuggestionsContext(thread) {
        return Object.assign(super.sortPartnerSuggestionsContext(...arguments), {
            recentChatPartnerIds: this.getRecentChatPartnerIds(),
            memberPartnerIds: new Set(
                thread?.channel?.channel_member_ids
                    .filter((member) => member.partner_id)
                    .map((member) => member.partner_id.id)
            ),
        });
    },
    /**
     * @param {number[]} partnerIds
     * @returns {Promise<import("models").DiscussChannel>}
     */
    async startChat(partnerIds) {
        const partners_to = [...new Set([this.self.id, ...partnerIds])];
        let chat;
        if (partners_to.length === 1) {
            chat = await this.joinChat(partners_to[0], true);
            chat.open({ focus: true, bypassCompact: true });
        } else if (partners_to.length === 2) {
            const correspondentId = partners_to.find(
                (partnerId) => partnerId !== this.store.self_user?.partner_id?.id
            );
            chat = await this.joinChat(correspondentId, true);
            chat.open({ focus: true, bypassCompact: true });
        } else {
            const users_to = [
                ...new Set([
                    this.self_user.id,
                    ...partnerIds
                        .map((partnerId) => this["res.partner"].get(partnerId)?.main_user_id?.id)
                        .filter(Boolean),
                ]),
            ];
            chat = await this.createGroupChat({ users_to });
        }
        return chat;
    },
};

patch(Store.prototype, storeServicePatch);
