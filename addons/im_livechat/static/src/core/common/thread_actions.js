import { LivechatTranslationMenu } from "@im_livechat/core/common/translation/translation_menu";
import { registerThreadAction, threadActionsRegistry } from "@mail/core/common/thread_actions";
import "@mail/discuss/call/common/thread_actions";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

registerThreadAction("restart", {
    condition: ({ ancestors, channel }) =>
        channel?.chatbot?.canRestart && !ancestors.inMessagingMenu,
    icon: "refresh",
    name: _t("Restart Conversation"),
    onSelected: ({ channel }) => {
        channel.chatWindow?.feedbackDoneResolver?.resolve(false);
        channel.chatbot.restart();
        channel.chatWindow?.open({ focus: true });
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
        return channel?.selfMemberType === "visitor"
            ? store.rtc.localChannel?.eq(channel)
            : super.condition(...arguments);
    },
});
