import { CW_LIVECHAT_STEP } from "@im_livechat/core/common/chat_window_model_patch";
import { registerThreadAction, threadActionsRegistry } from "@mail/core/common/thread_actions";
import "@mail/discuss/call/common/thread_actions";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

registerThreadAction("restart", {
    condition: ({ owner, thread }) =>
        !thread?.isArchived() &&
        thread?.chatbot?.canRestart &&
        !owner.isDiscussSidebarChannelActions,
    icon: "fa fa-fw fa-refresh",
    name: _t("Restart Conversation"),
    open: ({ owner, thread }) => {
        owner.props.chatWindow.livechatStep = CW_LIVECHAT_STEP.NONE;
        thread.chatbot.restart();
        owner.props.chatWindow.open({ focus: true });
    },
    sequence: 99,
    sequenceQuick: 15,
});

const callSettingsAction = threadActionsRegistry.get("call-settings");
patch(callSettingsAction, {
    condition({ store, thread }) {
        return thread?.channel_type === "livechat"
            ? !thread.isArchived() && store.rtc.state.channel?.eq(thread)
            : super.condition(...arguments);
    },
});
