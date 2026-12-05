import { FeedbackPanel } from "@im_livechat/core/common/feedback_panel";

import { ChatWindow } from "@mail/core/common/chat_window";

import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

Object.assign(ChatWindow.components, { FeedbackPanel });

patch(ChatWindow.prototype, {
    setup() {
        super.setup(...arguments);
        this.livechatService = useService("im_livechat.livechat");
    },
    async onClickNewSession() {
        this.props.chatWindow.feedbackDoneResolver.resolve(true);
        await this.livechatService.open();
    },
    canStartNewSession() {
        return (
            this.store.livechat_rule?.action !== "hide_button" &&
            Boolean(this.livechatService.options.channel_id)
        );
    },
    get showGiveFeedbackBtn() {
        if (this.channel.channel_type !== "livechat" || this.channel.livechat_rating) {
            return false;
        }
        return this.channel.chatbot?.completed || this.channel.livechat_end_dt;
    },
    get showBlankBeforeComposerHiddenText() {
        return this.channel?.channel_type === "livechat"
            ? !this.showGiveFeedbackBtn
            : super.showBlankBeforeComposerHiddenText;
    },
});
