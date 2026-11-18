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
        const lang = this.message.thread?.translationTargetLang();
        const locale = lang && new Intl.Locale(lang);
        // getTextInfo replaced the textInfo getter, which some browsers still only have
        return (locale?.getTextInfo?.() ?? locale?.textInfo)?.direction ?? "auto";
    },

    livechatTranslatedText() {
        const target = this.message.thread?.translationTargetLangName();
        if (!target) {
            return _t("Translated from %(source)s", { source: this.message.translationSource });
        }
        return _t("Translated from %(source)s to %(target)s", {
            source: this.message.translationSource,
            target,
        });
    },
});
