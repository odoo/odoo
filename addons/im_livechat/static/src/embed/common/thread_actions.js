import { LivechatTranslationMenu } from "@im_livechat/embed/common/translation/translation_menu";
import { registerThreadAction, threadActionsRegistry } from "@mail/core/common/thread_actions";
import "@mail/discuss/call/common/thread_actions";
import "@mail/discuss/core/common/thread_actions";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

registerThreadAction("restart", {
    condition: ({ ancestors, channel }) =>
        channel?.chatbot?.canRestart && !ancestors.inMessagingMenu,
    icon: "refresh",
    name: _t("Restart Conversation"),
    onSelected: ({ channel }) => {
        channel.chatWindow.feedbackDoneResolver?.resolve(false);
        channel.chatbot.restart();
        channel.chatWindow.open({ focus: true });
    },
    sequence: 99,
    sequenceQuick: 15,
});
registerThreadAction("translate", {
    closingModeAsDropdown: "none",
    condition: ({ ancestors, thread }) =>
        thread?.hasVisitorTranslation() && !ancestors.inMessagingMenu,
    icon: "translate",
    name: _t("Translate"),
    panel: { component: LivechatTranslationMenu, props: ({ thread }) => ({ thread }) },
    sequence: 98,
    sequenceQuick: 25,
});

const callSettingsAction = threadActionsRegistry.get("call-settings");
patch(callSettingsAction, {
    condition({ channel, store }) {
        return channel?.channel_type === "livechat"
            ? store.rtc.localChannel?.eq(channel)
            : super.condition(...arguments);
    },
});

/**
 * On small screens, the header has no close button: leaving is how a visitor ends the live chat.
 *
 * @param {import("@mail/core/common/thread_actions").ThreadActionParams} params
 */
function isLeaveClosingChatWindow({ ancestors, channel, store }) {
    return channel?.channel_type === "livechat" && ancestors.inChatWindow && store.ui.isSmall();
}
patch(threadActionsRegistry.get("leave"), {
    condition(params) {
        return isLeaveClosingChatWindow(params)
            ? params.channel.livechatShouldAskLeaveConfirmation
            : super.condition(...arguments);
    },
    onSelected(params) {
        return isLeaveClosingChatWindow(params)
            ? params.channel.chatWindow.requestClose()
            : super.onSelected(...arguments);
    },
});
