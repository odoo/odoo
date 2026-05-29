import { openChannelInvitationDialog } from "@mail/discuss/core/common/channel_invitation";
import {
    MENU_TABS,
    MessagingMenu,
} from "@mail/core/public_web/messaging_menu/messaging_menu_model";
import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";
import { MessagingMenuEmptyChannel } from "@mail/discuss/core/public_web/messaging_menu_empty_channel";
import { compareChannels, compareMeetings } from "@mail/discuss/core/public_web/meeting_compare";
import { getDraftChannelIds } from "@mail/discuss/core/public_web/messaging_menu_tab_model_patch";
import { fields } from "@mail/model/export";
import { markup } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

MENU_TABS.CHAT = "chat";
MENU_TABS.CHANNEL = "channel";
MENU_TABS.MEETING = "meeting";

/** @type {import("models").MessagingMenu} */
const messagingMenuPatch = {
    setup() {
        super.setup(...arguments);
        /** @type {Promise|undefined} first page of a channel tab, see `prefetchChannelTab` */
        this.channelTabPrefetch = undefined;
        this.chatTab = fields.One("MessagingMenuTab", {
            compute() {
                return {
                    id: MENU_TABS.CHAT,
                    recordType: "discuss.channel",
                    includesChannel: (c) =>
                        c.self_member_id?.is_pinned &&
                        ["chat", "group"].includes(c.channel_type) &&
                        !c.isMeetingOrMeetingChild,
                    icon: "group",
                    iconClass: "oi-filled",
                    sequence: 15,
                    label: _t("Chats"),
                    emptyState: {
                        title: _t("No messages yet!"),
                        subtitle: _t("Chat with your coworkers on desktop or on mobile."),
                    },
                    filters: [
                        {
                            id: "chat_unread",
                            text: _t("Unread"),
                            includesChannel: (c) => c.isUnread,
                        },
                        {
                            id: "chat_group",
                            text: _t("Group"),
                            includesChannel: (c) => c.channel_type === "group",
                        },
                    ],
                    actions:
                        this.store.self_user?.share === false
                            ? [
                                  {
                                      id: "new_chat",
                                      icon: "add",
                                      text: _t("Chat"),
                                      onClick: () => openChannelInvitationDialog(this.store.dialog),
                                  },
                              ]
                            : [],
                };
            },
        });
        this.channelTab = fields.One("MessagingMenuTab", {
            compute() {
                return {
                    id: MENU_TABS.CHANNEL,
                    recordType: "discuss.channel",
                    includesChannel: (c) =>
                        c.channel_type === "channel" &&
                        Boolean(
                            c.isLocallyPinned || c.self_member_id?.is_pinned || c.needactionCounter
                        ),
                    icon: "tag",
                    sequence: 30,
                    label: _t("Channels"),
                    emptyState: {
                        title: _t("Stay updated on your favourite topics"),
                        subtitle: _t("Find channels to follow below"),
                        component: MessagingMenuEmptyChannel,
                    },
                    filters: [
                        {
                            id: "channel_unread",
                            text: _t("Unread"),
                            includesChannel: (c) => c.isUnread,
                        },
                        {
                            id: "channel_thread",
                            text: _t("Thread"),
                            includesChannel: (c) => Boolean(c.parent_channel_id),
                        },
                    ],
                    actions:
                        this.store.action && this.store.self_user?.share === false
                            ? [
                                  {
                                      id: "new_channel",
                                      text: _t("Channel"),
                                      icon: "add",
                                      title: _t("New channel"),
                                      onClick: () => this.openChannels(),
                                  },
                              ]
                            : [],
                };
            },
        });
        this.meetingTab = fields.One("MessagingMenuTab", {
            compute() {
                return {
                    id: MENU_TABS.MEETING,
                    recordType: "discuss.channel",
                    includesChannel: (c) =>
                        c.channel_type === "group" &&
                        c.self_member_id?.is_pinned &&
                        c.isMeetingOrMeetingChild,
                    compareChannels: compareMeetings,
                    icon: "videocam",
                    iconClass: "oi-filled",
                    sequence: 45,
                    label: _t("Meetings"),
                    emptyState: {
                        title: _t("No video conference planned!"),
                        subtitle: markup`${_t(
                            "Collaborate with coworkers and customers in video calls."
                        )}<br/>${_t("No install needed.")}`,
                    },
                    filters: [
                        {
                            id: "meeting_today",
                            text: _t("Today"),
                            includesChannel: (c) => c.has_meeting_today,
                            isDefault: true,
                            sequence: 10,
                        },
                        {
                            id: "meeting_unread",
                            text: _t("Unread"),
                            compareChannels,
                            includesChannel: (c) => c.isUnread,
                            sequence: 20,
                        },
                        {
                            id: "meeting_thread",
                            text: _t("Thread"),
                            compareChannels,
                            includesChannel: (c) => Boolean(c.parent_channel_id),
                            sequence: 30,
                        },
                    ],
                    actions:
                        this.store.self_user?.share === false
                            ? [
                                  {
                                      id: "start_meeting",
                                      icon: "video_call",
                                      iconClass: "oi-filled",
                                      text: _t("Meeting"),
                                      title: _t("New Meeting"),
                                      subActions: [
                                          {
                                              id: "start_now",
                                              text: _t("Start Now"),
                                              onClick: () => this.store.requestStartMeeting(),
                                          },
                                          ...this.extraTabActions(MENU_TABS.MEETING),
                                      ],
                                  },
                              ]
                            : [],
                };
            },
        });
    },
    async openChannels() {
        const action = await this.store.action.loadAction("mail.discuss_channel_action");
        this.store.action.doAction({
            ...action,
            context: { ...action.context, dialog_size: "extra-large" },
            target: "new",
        });
    },
    /**
     * Fetches the first page of the tab of a channel the discuss app opens on, before the
     * channel is known: the server takes the first tab containing it, else the channel tab,
     * which the app opens for a channel the user didn't join. The page is used by the first load
     * of that tab, see `MessagingMenuTab._fetchPage`.
     *
     * @param {number} channelId
     */
    prefetchChannelTab(channelId) {
        // Same priority as `primaryMessagingMenuTab`.
        const tabs = this.allTabs
            .filter((tab) => tab.recordType === "discuss.channel")
            .sort((t1, t2) => t1.appWide - t2.appWide);
        const filterIdsByTabId = Object.fromEntries(
            tabs.map((tab) => [tab.id, tab._filterIds(tab.defaultFilter)])
        );
        const dataRequest = this.store.DataResponse.createRequest();
        this.channelTabPrefetch = this.store
            ._fetchStoreDataRpc([
                [
                    "/mail/messaging_menu/discuss.channel/load_more",
                    {
                        channel_id: channelId,
                        default_tab_id: this.channelTab.id,
                        draft_ids: getDraftChannelIds(),
                        exclude_ids: [channelId],
                        filter_ids_by_tab_id: filterIdsByTabId,
                        limit: MessagingMenuTab.LOAD_MORE_LIMIT,
                    },
                    dataRequest.id,
                ],
            ])
            .then(async (data) => {
                // Inserting the channels takes a while: the app shows its header first.
                await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
                this.store.insert(data);
                const { tab_id, channels } = await dataRequest._resultResolvers.promise;
                return { tab_id, filterIds: filterIdsByTabId[tab_id], channels };
            })
            // The tab loads its first page itself.
            .catch(() => undefined);
    },
    /** @override */
    get odooBotNotificationsTab() {
        return this.chatTab;
    },
    /** @override */
    notificationMatchesExtra(message) {
        return super.notificationMatchesExtra(message) && !message.thread?.channel;
    },
};
patch(MessagingMenu.prototype, messagingMenuPatch);
