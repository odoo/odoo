import { fields } from "@mail/core/common/record";
import { Thread } from "@mail/core/common/thread_model";
import "@mail/discuss/core/common/thread_model_patch";
import { generateEmojisOnHtml } from "@mail/utils/common/format";

import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { Deferred } from "@web/core/utils/concurrency";

/** @type {typeof Thread} */
const threadStaticPatch = {
    async getOrFetch(data, fieldNames = []) {
        const thread = await super.getOrFetch(...arguments);
        if (thread) {
            return thread;
        }
        // wait for restore of livechatService.savedState as channel might be inserted from there
        await this.store.isReady;
        return super.getOrFetch(...arguments);
    },
};
patch(Thread, threadStaticPatch);

patch(Thread.prototype, {
    setup() {
        super.setup();
        this.livechat_operator_id = fields.One("res.partner");
        this.chatbotTypingMessage = fields.One("mail.message", {
            compute() {
                if (this.chatbot) {
                    return {
                        id: -0.1 - this.id,
                        thread: this,
                        author_id: this.livechat_operator_id,
                    };
                }
            },
        });
        this.livechatWelcomeMessage = fields.One("mail.message", {
            compute() {
                if (this.hasWelcomeMessage) {
                    const livechatService = this.store.env.services["im_livechat.livechat"];
                    return {
                        id: -0.2 - this.id,
                        body: livechatService.options.default_message,
                        thread: this,
                        author_id: this.livechat_operator_id,
                    };
                }
            },
        });
        this.persistedThread = fields.One("Thread");
        /**
         * Deferred that resolves once a newly persisted thread is ready to swap
         * with its temporary counterpart (i.e. when the first message is displayed
         * or, with a chatbot, when the actions following the persist call are done
         * to avoid flickering).
         *
         * @type {Deferred}
         */
        this.readyToSwapDeferred = new Deferred();
        this._toggleChatbot = fields.Attr(false, {
            compute() {
                return Boolean(this.chatbot && !this.chatbot.completed && !this.livechat_end_dt);
            },
            onUpdate() {
                const shouldToggle = this._toggleChatbot;
                this.isLoadedDeferred.then(() => {
                    if (shouldToggle) {
                        this.chatbot.start();
                    } else {
                        this.chatbot?.stop();
                    }
                });
            },
            eager: true,
        });
        this.storeAsActiveLivechats = fields.One("Store", {
            compute() {
                return this.channel_type === "livechat" && !this.livechat_end_dt
                    ? this.store
                    : null;
            },
        });
        this.storeAsActiveVisitorLivechats = fields.One("Store", {
            /** @this {import("models").Thread} */
            compute() {
                return !this.livechat_end_dt &&
                    (this.self_member_id?.eq(this.livechatVisitorMember) || this.isTransient)
                    ? this.store
                    : null;
            },
            inverse: "activeVisitorLivechats",
        });
        this.requested_by_operator = false;
    },
    /** @returns {boolean} */
    get isLastMessageFromCustomer() {
        return this.newestPersistentOfAllMessage?.isSelfAuthored;
    },

    get membersThatCanSeen() {
        return super.membersThatCanSeen.filter((member) => member.livechat_member_type !== "bot");
    },

    get avatarUrl() {
        if (this.channel_type !== "livechat") {
            return super.avatarUrl;
        }
        if (this.livechatVisitorMember && this.self_member_id?.notEq(this.livechatVisitorMember)) {
            return this.livechatVisitorMember.avatarUrl;
        }
        return this.livechat_operator_id.avatarUrl;
    },
    get displayName() {
        if (
            this.channel_type === "livechat" &&
            this.livechatVisitorMember &&
            this.self_member_id?.notEq(this.livechatVisitorMember)
        ) {
            return this.self_member_id.custom_channel_name || this.livechatVisitorMember.name;
        }
        if (this.channel_type === "livechat" && this.livechat_operator_id) {
            return this.getPersonaName(this.livechat_operator_id);
        }
        return super.displayName;
    },
    get hasWelcomeMessage() {
        return this.channel_type === "livechat" && !this.chatbot && !this.requested_by_operator;
    },
    /** @override */
    onNewSelfMessage() {
        super.onNewSelfMessage(...arguments);
        if (!this.chatbot) {
            this.readyToSwapDeferred.resolve();
        }
    },
    /** @returns {Promise<import("models").Message} */
    async post(body, postData, extraData = {}) {
        if (
            this.chatbot &&
            !this.chatbot.forwarded &&
            this.chatbot.currentStep?.step_type !== "free_input_multi"
        ) {
            this.chatbot.isProcessingAnswer = true;
        }
        if (this.channel_type === "livechat" && this.isTransient) {
            // For smoother transition: post the temporary message and set the
            // selected chat bot answer if any. Then, simulate the chat bot is
            // typing (2 ** 31 - 1 is the greatest value supported by
            // `setTimeout`).
            if (this.chatbot && extraData.selected_answer_id) {
                this.chatbot.currentStep.selectedAnswer = this.store["chatbot.script.answer"].get(
                    extraData.selected_answer_id
                );
            }
            const authorModelName = this.store.self?.Model.getName();
            const temporaryMsg = this.store["mail.message"].insert({
                author_id: authorModelName === "res.partner" ? this.store.self : undefined,
                author_guest_id: authorModelName === "mail.guest" ? this.store.self : undefined,
                body: await generateEmojisOnHtml(body, { allowEmojiLoading: false }),
                id: this.store.getNextTemporaryId(),
                isPending: !this.chatbot,
                model: "discuss.channel",
                res_id: this.id,
                thread: this,
            });
            this.messages.push(temporaryMsg);
            if (this.chatbot?.currentStep?.step_type !== "free_input_multi") {
                this?.chatbot?._simulateTyping(2 ** 31 - 1);
            }
            const thread = await this.store.env.services["im_livechat.livechat"].persist(this);
            if (this.store.self_partner) {
                temporaryMsg.author_id = this.store.self_partner; // Might have been created after persist.
            } else {
                temporaryMsg.author_guest_id = this.store.self_guest;
            }
            if (!thread) {
                return;
            }
            await thread.isLoadedDeferred;
            return thread.post(...arguments).then(() => thread.readyToSwapDeferred.resolve());
        }
        const message = await super.post(...arguments);
        if (this.chatbot?.currentStep?.step_type === "free_input_multi") {
            // Multi-line answers are processed after a debounce delay: do not wait to swap
            // temporary thread with persisted one.
            this.chatbot.processAnswer(message);
        } else {
            await this.chatbot?.processAnswer(message);
        }
        return message;
    },

    get composerDisabled() {
        const step = this.chatbot?.currentStep;
        if (this.chatbot?.forwarded && !this.livechat_end_dt) {
            return false;
        }
        return (
            super.composerDisabled ||
            this.chatbot?.isProcessingAnswer ||
            (step &&
                !step.operatorFound &&
                (step.completed || !step.expectAnswer || step.answer_ids.length > 0))
        );
    },

    get composerDisabledText() {
        const text = super.composerDisabledText;
        if (text || !this.chatbot) {
            return text;
        }
        if (this.chatbot.completed) {
            return _t("This livechat conversation has ended.");
        }
        if (
            this.chatbot.currentStep?.step_type === "question_selection" &&
            !this.chatbot.currentStep.selectedAnswer
        ) {
            return _t("Select an option above");
        }
        return _t("Say something");
    },
});
