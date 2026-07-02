import { LivechatTranslationNotice } from "@im_livechat/core/common/translation/translation_notice";
import { Thread } from "@mail/core/common/thread";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

const { DateTime } = luxon;

Object.assign(Thread.components, { LivechatTranslationNotice });

patch(Thread.prototype, {
    get showVisitorDisconnected() {
        return (
            this.store.self.notEq(this.channel?.livechatVisitorMember?.persona) &&
            !this.channel?.livechat_end_dt &&
            this.channel?.livechatVisitorMember?.persona?.imStatusUI === "offline" &&
            this.channel?.livechatVisitorMember?.persona?.offline_since
        );
    },
    get disconnectedText() {
        const offlineSince = this.props.thread.channel?.livechatVisitorMember.persona.offline_since;
        if (!offlineSince) {
            return _t("Visitor is disconnected");
        }
        if (offlineSince.hasSame(DateTime.now(), "day")) {
            return _t("Visitor is disconnected since %(time)s", {
                time: offlineSince.toLocaleString(DateTime.TIME_SIMPLE),
            });
        }
        if (offlineSince.hasSame(DateTime.now().minus({ day: 1 }), "day")) {
            return _t("Visitor is disconnected since yesterday at %(time)s", {
                time: offlineSince.toLocaleString(DateTime.TIME_SIMPLE),
            });
        }
        return _t("Visitor is disconnected");
    },
    onClickRetry() {
        if (!this.channel?.chatbotTriggerFailedError) {
            return super.onClickRetry(...arguments);
        }
        this.channel.chatbotTriggerFailedError = null;
        this.channel.chatbot._runUntilUserInputStep();
    },
    get isInErrorState() {
        return this.channel?.chatbotTriggerFailedError || super.isInErrorState;
    },
    get errorStateText() {
        if (this.channel?.chatbotTriggerFailedError) {
            return _t("An error occurred while processing your answer.");
        }
        return super.errorStateText;
    },
    showNewMessageLine() {
        return (
            (!this.channel?.chatbot || this.channel.selfMemberType !== "visitor") &&
            super.showNewMessageLine(...arguments)
        );
    },
});
