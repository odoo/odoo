import { Thread } from "@mail/core/common/thread_model";
import "@mail/discuss/core/common/thread_model_patch";

import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";

patch(Thread.prototype, {
    setup() {
        super.setup(...arguments);
        this._prevComposerDisabled = false;
        /** @type {string|undefined} language picked to translate into, such as "fr" or "zh-CN" */
        this.livechatTranslationLang = this.localStorage(undefined);
        /** @type {Promise<void>|undefined} */
        this.readyToSwapPromise = undefined;
        /** @type {((value: unknown) => void)|undefined} */
        this.resolveReadyToSwap = undefined;
        this.onChange(
            () => [this.composerDisabled],
            function onChangeComposerDisabled(composerDisabled) {
                if (!composerDisabled && this._prevComposerDisabled) {
                    this.composer.autofocus++;
                }
                this._prevComposerDisabled = composerDisabled;
            }
        );
    },
    /**
     * @override
     * @param {import("models").Persona} persona
     */
    getPersonaName(persona) {
        if (this.channel?.channel_type === "livechat" && persona?.user_livechat_username) {
            return persona.user_livechat_username;
        }
        return super.getPersonaName(persona);
    },
    async post() {
        if (this.channel?.selfMemberType !== "visitor") {
            return super.post(...arguments);
        }
        if (
            this.channel.chatbot &&
            !this.channel.livechat_agent_history_ids.length &&
            this.channel.chatbot.currentStep?.step_type !== "free_input_multi"
        ) {
            this.channel.chatbot.isProcessingAnswer = true;
        }
        const message = await super.post(...arguments);
        if (this.channel?.chatbot?.currentStep?.step_type === "free_input_multi") {
            // Multi-line answers are processed after a debounce delay: do not wait to swap
            // temporary thread with persisted one.
            this.channel.chatbot.processAnswer(message);
        } else {
            await this.channel?.chatbot?.processAnswer(message);
        }
        return message;
    },
    computeComposerDisabled() {
        if (this.channel?.selfMemberType !== "visitor") {
            return super.computeComposerDisabled(...arguments);
        }
        if (this.channel.livechat_agent_history_ids.length && !this.channel.livechat_end_dt) {
            return false;
        }
        const step = this.channel.chatbot?.currentStep;
        return Boolean(
            this.channel.chatbot?.isProcessingAnswer ||
                (step &&
                    !step.operatorFoundEver &&
                    (step.completed || !step.expectAnswer || step.answer_ids.length > 0))
        );
    },
    get shouldTranslateNewMessages() {
        if (this.hasVisitorTranslation()) {
            return this.autoTranslateEnabled === undefined ? true : this.autoTranslateEnabled;
        }
        return super.shouldTranslateNewMessages;
    },
    hasVisitorTranslation() {
        return (
            this.store.hasMessageTranslationFeature &&
            this.channel?.self_member_id?.livechat_member_type === "visitor"
        );
    },
    /** @param {string} lang */
    async selectTranslationLang(lang) {
        if (lang !== this.translationTargetLang()) {
            for (const message of this.messages) {
                message.showTranslation = false;
                message.translationErrors = undefined;
                message.translationSource = undefined;
                message.translationValue = undefined;
            }
        }
        this.autoTranslateEnabled = true;
        this.livechatTranslationLang = lang;
        const messages = this.messages.filter(
            (m) => m.isTranslatable && !m.isBodyEmpty && !m.isNotification
        );
        const messageIds = messages.filter((m) => !m.translationValue).map((m) => m.id);
        const translations = messageIds.length
            ? rpc("/mail/message/translate", { message_ids: messageIds, target_lang: lang })
            : Promise.resolve({});
        await Promise.all(
            messages.map((m) => m.translate(translations.then((result) => result?.[m.id])))
        );
    },
    showOriginalMessages() {
        this.autoTranslateEnabled = false;
        for (const message of this.messages) {
            message.showTranslation = false;
            message.translationKeepLast.add(Promise.resolve());
        }
    },
    translationTargetLangName() {
        const lang = this.translationTargetLang();
        return this.store.translationLanguages.find(([code]) => code === lang)?.[1];
    },
    translationTargetLang() {
        if (!this.hasVisitorTranslation()) {
            return super.translationTargetLang();
        }
        return this.store.translationLanguages.some(
            ([code]) => code === this.livechatTranslationLang
        )
            ? this.livechatTranslationLang
            : this.store.translationDefaultLang;
    },
});
