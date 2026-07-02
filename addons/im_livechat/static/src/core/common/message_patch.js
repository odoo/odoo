import { Message } from "@mail/core/common/message";
import { mergeProps } from "@mail/utils/common/hooks";

import { useProps, t } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { url } from "@web/core/utils/urls";

patch(Message.prototype, {
    setup() {
        super.setup();
        mergeProps(this.props, useProps({ isTypingMessage: t.boolean().optional() }));
        this.url = url;
    },

    showChatbotAnswers() {
        const chatbotStep = this.props.message.chatbotStep;
        const channel = this.props.message.channel_id;
        return (
            chatbotStep?.answer_ids.length > 0 &&
            channel?.selfMemberType === "visitor" &&
            !(chatbotStep.selectedAnswerEver || channel.chatbot?.completed)
        );
    },

    /**
     * @param {import("@im_livechat/core/common/chatbot_step_model").StepAnswer} answer
     */
    answerChatbot(answer) {
        if (this.props.message.disableChatbotAnswers) {
            return;
        }
        this.props.message.disableChatbotAnswers = true;
        return this.props.message.thread.post(answer.name, {}, { selected_answer_id: answer.id });
    },

    /** Direction of the language of the translation, as "auto" misses a translation Owl renders. */
    livechatTranslationDir() {
        if (this.message.channel_id?.selfMemberType !== "visitor") {
            return undefined;
        }
        const lang = this.message.thread?.translationTargetLang();
        const locale = lang && new Intl.Locale(lang);
        // textInfo for browsers without getTextInfo(), to remove when they all have it
        return (locale?.getTextInfo?.() ?? locale?.textInfo)?.direction ?? "auto";
    },

    livechatTranslatedText() {
        const target = this.message.thread?.translationTargetLangName();
        if (!target) {
            return _t("Translated from %(source_lang)s", {
                source_lang: this.message.translationSource,
            });
        }
        return _t("Translated from %(source_lang)s to %(target_lang)s", {
            source_lang: this.message.translationSource,
            target_lang: target,
        });
    },
});
