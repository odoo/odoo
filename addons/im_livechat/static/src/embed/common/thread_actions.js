import { LivechatTranslationMenu } from "@im_livechat/embed/common/translation/translation_menu";
import { registerThreadAction, threadActionsRegistry } from "@mail/core/common/thread_actions";
import "@mail/discuss/call/common/thread_actions";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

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
registerThreadAction("translate", {
    condition: ({ owner, thread }) =>
        thread?.hasVisitorTranslation() && !owner.isDiscussSidebarChannelActions,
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
