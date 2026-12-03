import { Thread } from "@mail/core/common/thread_model";
import "@mail/discuss/core/common/thread_model_patch";
import { generateEmojisOnHtml } from "@mail/utils/common/format";

import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";

patch(Thread.prototype, {
    setup() {
        super.setup();
        const { promise, resolve } = Promise.withResolvers();
        /**
         * Promise that resolves once a newly persisted thread is ready to swap
         * with its temporary counterpart (i.e. when the actions following the
         * persist call are done to avoid flickering).
         *
         * @type {Promise<void>}
         */
        this.readyToSwapPromise = promise;
        this.resolveReadyToSwap = resolve;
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
    /** @returns {Promise<import("models").Message} */
    async post(body, postData, extraData = {}) {
        if (
            this.channel?.chatbot &&
            !this.channel.livechat_agent_history_ids.length &&
            this.channel.chatbot.currentStep?.step_type !== "free_input_multi"
        ) {
            this.channel.chatbot.isProcessingAnswer = true;
        }
        if (this.channel?.channel_type === "livechat" && this.isTransient) {
            // For smoother transition: post the temporary message and set the
            // selected chat bot answer if any. Then, simulate the chat bot is
            // typing (2 ** 31 - 1 is the greatest value supported by
            // `setTimeout`).
            if (this.channel.chatbot && extraData.selected_answer_id) {
                this.channel.chatbot.currentStep.selectedAnswer = this.store[
                    "chatbot.script.answer"
                ].get(extraData.selected_answer_id);
            }
            const authorModelName = this.store.self?.Model.getName();
            const temporaryMsg = this.store["mail.message"].insert({
                author_id: authorModelName === "res.partner" ? this.store.self : undefined,
                author_guest_id: authorModelName === "mail.guest" ? this.store.self : undefined,
                body: await generateEmojisOnHtml(body, { allowEmojiLoading: false }),
                id: this.store.getNextTemporaryId(),
                thread: this,
            });
            this.messages.push(temporaryMsg);
            if (this.channel.chatbot?.currentStep?.step_type !== "free_input_multi") {
                this.channel.chatbot?._simulateTyping(2 ** 31 - 1);
            }
            const channel = await this.store.env.services["im_livechat.livechat"].persist(this);
            if (this.store.self_partner) {
                temporaryMsg.author_id = this.store.self_partner; // Might have been created after persist.
            } else {
                temporaryMsg.author_guest_id = this.store.self_guest;
            }
            if (!channel) {
                return;
            }
            await channel.isLoadedPromise;
            return channel.post(...arguments).then(() => channel.resolveReadyToSwap());
        }
        const message = await super.post(...arguments);
        if (!message) {
            // Not posted, e.g. when all its uploads were cancelled: no answer to process.
            if (this.channel?.chatbot) {
                this.channel.chatbot.isProcessingAnswer = false;
            }
            return;
        }
        if (this.channel?.chatbot?.currentStep?.step_type === "free_input_multi") {
            // Multi-line answers are processed after a debounce delay: do not wait to swap
            // temporary thread with persisted one.
            this.channel.chatbot.processAnswer(message);
        } else {
            await this.channel?.chatbot?.processAnswer(message);
        }
        return message;
    },

    /**
     * Show the persisted thread even when the message failed to be posted.
     *
     * The message can then be retried there. `post` cannot do it, as it only
     * ends once the message is posted or discarded.
     */
    async _postPendingMessage() {
        const message = await super._postPendingMessage(...arguments);
        if (!message) {
            this.resolveReadyToSwap();
        }
        return message;
    },

    computeComposerDisabled() {
        if (this.channel?.channel_type !== "livechat") {
            return super.computeComposerDisabled(...arguments);
        }
        if (this.channel?.livechat_agent_history_ids.length && !this.channel.livechat_end_dt) {
            return false;
        }
        const step = this.channel?.chatbot?.currentStep;
        return Boolean(
            this.channel?.chatbot?.isProcessingAnswer ||
                (step &&
                    !step.operatorFoundEver &&
                    (step.completed || !step.expectAnswer || step.answer_ids.length > 0))
        );
    },
    /** @override */
    fetchMessagesData({ fetchParams, routeParams = {} } = {}) {
        if (this.livechatTranslationLang) {
            routeParams = { ...routeParams, translation_lang: this.livechatTranslationLang };
        }
        return super.fetchMessagesData({ fetchParams, routeParams });
    },
    get shouldTranslateNewMessages() {
        if (this.hasVisitorTranslation()) {
            return this.autoTranslateEnabled === undefined ? true : this.autoTranslateEnabled;
        }
        return super.shouldTranslateNewMessages;
    },
    hasVisitorTranslation() {
        return (
            this.channel?.channel_type === "livechat" &&
            this.channel.self_member_id?.livechat_member_type === "visitor" &&
            this.store.hasMessageTranslationFeature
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
