import { registerThreadAction } from "@mail/core/common/thread_actions";

import { _t } from "@web/core/l10n/translation";
import { LivechatChannelInfoList } from "@im_livechat/core/web/livechat_channel_info_list";
import { LivechatStatusSelection } from "@im_livechat/core/web/livechat_status_selection";
import { patch } from "@web/core/utils/patch";
import { joinChannelAction } from "@mail/discuss/core/public_web/thread_actions";

registerThreadAction("livechat-info", {
    condition: ({ ancestors, channel, store }) =>
        channel?.channel_type === "livechat" &&
        store.self_user?.share === false &&
        !ancestors.inMessagingMenu,
    // Not the icon of the details, so that the two are told apart.
    icon: "contact_page",
    name: _t("Information"),
    panel: {
        component: LivechatChannelInfoList,
        // Closed by the user, not for another panel such as the details.
        onClose: ({ action, nextActiveAction, store }) => {
            if (action.condition && !nextActiveAction) {
                store.discuss.isLivechatInfoPanelOpenByDefault = false;
            }
        },
        onOpen: ({ store }) => {
            store.discuss.isLivechatInfoPanelOpenByDefault = true;
        },
        props: ({ thread }) => ({ thread }),
    },
    sequence: ({ ancestors }) => (ancestors.inDiscussContent ? 40 : 10),
    sequenceGroup: ({ ancestors }) => (ancestors.inDiscussContent ? 10 : 7),
});
registerThreadAction("livechat-status", {
    condition: ({ ancestors, channel, store }) =>
        channel?.channel_type === "livechat" &&
        store.has_access_livechat &&
        !channel.livechat_end_dt &&
        !ancestors.inDiscussContent,
    icon: ({ channel, store }) => {
        const btn = store.livechatStatusButtons.find(
            (btn) => btn.status === channel.livechat_status
        );
        if (!btn) {
            return undefined;
        }
        return {
            template: "im_livechat.LivechatStatusLabel",
            params: { btn, inThreadActions: true },
        };
    },
    name: ({ channel }) => channel.livechatStatusLabel,
    nameClass: "fst-italic small",
    panel: {
        component: LivechatStatusSelection,
        props: ({ thread }) => ({ thread }),
    },
    sequence: ({ ancestors }) => (ancestors.inMessagingMenu ? 10 : 5),
    sequenceGroup: ({ ancestors }) => (ancestors.inMessagingMenu ? 5 : 7),
});

patch(joinChannelAction, {
    condition({ channel }) {
        return super.condition(...arguments) && !channel?.livechat_end_dt;
    },
    async onSelected({ channel, store }) {
        if (channel.livechat_status === "need_help") {
            const hasJoined = await store.orm.call(
                "discuss.channel",
                "livechat_join_channel_needing_help",
                [[channel.id]]
            );
            if (!hasJoined && channel?.isDisplayed) {
                store.notification.add(_t("Someone has already joined this conversation"), {
                    type: "warning",
                });
            }
        } else {
            super.onSelected(...arguments);
        }
    },
});
