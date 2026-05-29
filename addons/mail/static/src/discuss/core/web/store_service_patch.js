import { Store } from "@mail/core/common/store_plugin";
import { AvatarCard } from "@mail/core/web/avatar_card/avatar_card";
import { compareDatetime } from "@mail/utils/common/misc";

import { router } from "@web/core/browser/router";
import { patch } from "@web/core/utils/patch";

/** @type {import("models").Store} */
const StorePatch = {
    initialize() {
        super.initialize(...arguments);
        if (!this.discuss.isActive) {
            return;
        }
        // Same fallback as `DiscussClientAction.getActiveId`.
        const activeId =
            router.current.active_id ?? (this.ui.isSmall() ? undefined : this.discuss.lastActiveId);
        const channelId = /^discuss\.channel_(\d+)$/.exec(activeId)?.[1];
        if (channelId) {
            this["discuss.channel"].fetchForDiscussApp(parseInt(channelId));
            this.messagingMenu.prefetchChannelTab(parseInt(channelId));
        }
    },
    /** @returns {import("models").DiscussChannel[]} */
    getSelfImportantChannels() {
        return this.getSelfRecentChannels().filter((channel) => channel.importantCounter > 0);
    },
    /** @returns {import("models").DiscussChannel[]} */
    getSelfRecentChannels() {
        return [...this["discuss.channel"].records.values()]
            .filter((channel) => channel.self_member_id)
            .sort((a, b) => compareDatetime(b.lastInterestDt, a.lastInterestDt) || b.id - a.id);
    },
    onLinkFollowed(fromThread) {
        super.onLinkFollowed(...arguments);
        if (!this.ui.isSmall() && fromThread?.channel) {
            fromThread.open({ focus: false });
        }
    },
    /**
     * @override
     * @param {MouseEvent} ev
     * @param {number} id
     */
    onClickPartnerMention(ev, id) {
        this.popover.add(ev.target, AvatarCard, {
            id,
            model: "res.partner",
        });
    },
};
patch(Store.prototype, StorePatch);
