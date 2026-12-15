import {
    MENU_TABS,
    MessagingMenu,
} from "@mail/core/public_web/messaging_menu/messaging_menu_model";
import { compareChannels } from "@mail/discuss/core/public_web/meeting_compare";
import { fields } from "@mail/model/export";
import { compareDatetime } from "@mail/utils/common/misc";

import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";

import "@mail/discuss/core/public_web/messaging_menu_model_patch";

MENU_TABS.LIVECHAT = "livechat";

/**
 * The live chats of others first: the ones looking for help waiting the longest first, so that
 * opening one or receiving a message keeps them in place. Then the own live chats, in the
 * default order.
 *
 * @param {import("models").DiscussChannel} channel1
 * @param {import("models").DiscussChannel} channel2
 */
export function compareLivechats(channel1, channel2) {
    if (Boolean(channel1.self_member_id) !== Boolean(channel2.self_member_id)) {
        return channel1.self_member_id ? 1 : -1;
    }
    if (channel1.self_member_id) {
        return compareChannels(channel1, channel2);
    }
    const needsHelp1 = channel1.livechat_status === "need_help";
    const needsHelp2 = channel2.livechat_status === "need_help";
    if (needsHelp1 !== needsHelp2) {
        return needsHelp1 ? -1 : 1;
    }
    if (!needsHelp1) {
        return compareChannels(channel1, channel2);
    }
    return (
        compareDatetime(
            channel1.livechat_looking_for_help_since_dt,
            channel2.livechat_looking_for_help_since_dt
        ) || channel1.id - channel2.id
    );
}

/** @type {MessagingMenu} */
const messagingMenuModelPatch = {
    setup() {
        super.setup(...arguments);
        this.livechatTab = fields.One("MessagingMenuTab", {
            compute() {
                if (user.isInternalUser && !user.isRegularUser) {
                    return;
                }
                const isInLivechatChannel = [
                    ...this.store["im_livechat.channel"].records.values(),
                ].some((c) => c.are_you_inside);
                return {
                    id: MENU_TABS.LIVECHAT,
                    icon: "mode_comment",
                    activeIcon: "mode_comment",
                    label: _t("Live Chats"),
                    sequence: 90,
                    emptyState: {
                        title: _t("No Livechat Session!"),
                        subtitle: _t("Engage with visitors to convert leads or offer services."),
                        action:
                            this.store.env.services.action && !isInLivechatChannel
                                ? {
                                      text: _t("Connect"),
                                      onClick: () =>
                                          this.store.env.services.action.doAction(
                                              "im_livechat.im_livechat_channel_action"
                                          ),
                                  }
                                : undefined,
                    },
                    filters: [
                        {
                            id: "livechat_unread",
                            text: _t("Unread"),
                            includesChannel: (c) => c.isUnread,
                        },
                        ...(this.store.has_access_livechat
                            ? [
                                  {
                                      id: "livechat_need_help",
                                      text: _t("Help needed"),
                                      includesChannel: (c) => c.livechat_status === "need_help",
                                  },
                              ]
                            : []),
                    ],
                    actions:
                        this.store.has_access_livechat && this.store.env.services.action
                            ? [
                                  {
                                      id: "livechat_channels",
                                      icon: "add",
                                      text: _t("Channel"),
                                      title: _t("Join or leave live chat channels"),
                                      onClick: () => this.openLivechatChannels(),
                                  },
                              ]
                            : [],
                    includesChannel: (c) =>
                        c.channel_type === "livechat" &&
                        (c.self_member_id?.is_pinned ||
                            c.isLocallyPinned ||
                            c.livechat_status === "need_help"),
                    compareChannels: compareLivechats,
                    getChannelSection: (c) =>
                        !c.self_member_id && c.livechat_status === "need_help"
                            ? {
                                  id: "looking_for_help",
                                  title: _t("Looking for help"),
                                  isFoldable: true,
                                  limit: 5,
                              }
                            : { id: "self", title: _t("My chats") },
                    recordType: "discuss.channel",
                };
            },
        });
    },
    async openLivechatChannels() {
        const actionService = this.store.env.services.action;
        const action = await actionService.loadAction("im_livechat.im_livechat_channel_action");
        actionService.doAction({
            ...action,
            context: { ...action.context, dialog_size: "extra-large" },
            target: "new",
        });
    },
    /** @override */
    get allTabChannelTypes() {
        if (!this.livechatTab) {
            return super.allTabChannelTypes;
        }
        return [
            ...super.allTabChannelTypes,
            {
                id: "livechat",
                label: _t("Live chats"),
                icon: "mode_comment",
            },
        ];
    },
};
patch(MessagingMenu.prototype, messagingMenuModelPatch);
