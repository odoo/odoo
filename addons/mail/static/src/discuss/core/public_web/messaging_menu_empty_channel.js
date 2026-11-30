import { StorePlugin } from "@mail/core/common/store_plugin";
import { MessagingMenuEmpty } from "@mail/core/public_web/messaging_menu/messaging_menu_empty";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import { Component, types, untrack, useEffect, usePlugin } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";

export class MessagingMenuEmptyChannel extends Component {
    static template = "mail.MessagingMenuEmptyChannel";
    static components = { MessagingMenuEmpty };

    setup() {
        super.setup(...arguments);
        this.props = usePropsPlus({
            close: propStatic(types.function().optional()),
            subtitle: types.string().optional(),
            title: types.string(),
        });
        this.store = usePlugin(StorePlugin);
        this.ui = usePlugin(UIPlugin);
        useEffect(() => {
            untrack(() => this.store.fetchMostPopularChannelsFetcher.fetch());
        });
    }

    /** @param {import("models").DiscussChannel} channel */
    getFollowersText(channel) {
        if (channel.member_count === 1) {
            return _t("1 follower");
        }
        return _t("%(count)s followers", { count: channel.member_count });
    }

    onClickFindMoreChannels() {
        this.env.services.action.doAction("mail.discuss_channel_action");
        this.props.close?.();
    }

    /** @param {import("models").DiscussChannel} channel */
    onClickFollow(channel) {
        if (channel.self_member_id) {
            channel.pinRpc();
            return;
        }
        channel.joinRpc();
    }
}
