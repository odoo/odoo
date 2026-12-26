import { Store } from "@mail/core/common/store_plugin";
import { fields } from "@mail/model/misc";
import { useSequential } from "@mail/utils/common/hooks";
import { normalize } from "@web/core/l10n/utils";
import { rpc } from "@web/core/network/rpc";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").Store} */
const StorePatch = {
    setup() {
        super.setup(...arguments);
        this.hasHiddenChannelsFetcher = this.makeCachedFetchData("has_hidden_channels");
        this.fetchSsearchConversationsSequential = useSequential();
        this.fetchMostPopularChannelsFetcher = this.makeCachedFetchData(
            "/mail/messaging_menu/get_most_popular_channels"
        );
        this.most_popular_channels = fields.Many("discuss.channel");
    },
    /** @param {string} searchValue */
    async searchConversations(searchValue) {
        const data = await this.fetchSsearchConversationsSequential(async () => {
            const knownChannelIds = [...this["discuss.channel"].records.values()]
                .filter(
                    (channel) =>
                        channel.fetchChannelInfoState === "fetched" &&
                        channel.self_member_id &&
                        channel.channel_type !== "chat" &&
                        normalize(channel.displayName).includes(searchValue)
                )
                .map((channel) => channel.id);
            const data = await rpc("/discuss/search", {
                term: searchValue,
                known_channel_ids: knownChannelIds,
            });
            return data;
        });
        this.insert(data);
    },
};
patch(Store.prototype, StorePatch);
