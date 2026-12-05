import { registerThreadAction, threadActionsRegistry } from "@mail/core/common/thread_actions";
import "@mail/discuss/call/common/thread_actions";

import { location } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { url } from "@web/core/utils/urls";

registerThreadAction("restart", {
    condition: ({ channel, owner }) =>
        channel?.chatbot?.canRestart && !owner.isDiscussSidebarChannelActions,
    icon: "refresh",
    name: _t("Restart Conversation"),
    onSelected: ({ channel, owner }) => {
        owner.props.chatWindow.feedbackDoneResolver?.resolve(false);
        channel.chatbot.restart();
        owner.props.chatWindow.open({ focus: true });
    },
    sequence: 99,
    sequenceQuick: 15,
});

registerThreadAction("open-in-discuss", {
    // Only once a human operator took over, as Discuss cannot run the chatbot
    // script, and not once ended, as the visitor rates the session here.
    condition: ({ ancestors, channel, store }) =>
        ancestors.inChatWindow &&
        store.self_user?.share === true &&
        channel?.channel_type === "livechat" &&
        !channel.isTransient &&
        channel.self_member_id?.livechat_member_type === "visitor" &&
        channel.livechat_agent_history_ids.length > 0 &&
        !channel.livechat_end_dt &&
        !store.ui.isSmall(),
    icon: "expand_content",
    name: _t("Open in Discuss"),
    onSelected: async ({ channel, store }) => {
        // Leave the call cleanly: it goes on for the operator, and the visitor
        // can join it again from Discuss.
        if (store.rtc?.localChannel?.eq(channel)) {
            await store.rtc.leaveCall(channel);
        }
        location.assign(url(`/discuss/channel/${channel.id}`));
    },
    sequence: 10,
    sequenceGroup: 5,
});

const callSettingsAction = threadActionsRegistry.get("call-settings");
patch(callSettingsAction, {
    condition({ channel, store }) {
        return channel?.channel_type === "livechat"
            ? store.rtc.localChannel?.eq(channel)
            : super.condition(...arguments);
    },
});
