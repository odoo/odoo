import { AND, fields, Record } from "@mail/model/export";
import { rpc, ConnectionAbortedError, ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { browser } from "@web/core/browser/browser";
import { debounce } from "@web/core/utils/timing";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";

export class Chatbot extends Record {
    static id = AND("script", "channel_id");
    static MESSAGE_DELAY = 400;
    static TYPING_DELAY = 500;
    // Time to wait without user input before considering a multi line step as
    // completed.
    static MULTILINE_STEP_DEBOUNCE_DELAY = 10000;

    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.channel_id],
            (channel_id) => {
                if (!channel_id) {
                    this.delete();
                }
            },
            { immediate: true, initialRun: false }
        );
    }

    /**
     * Pair identifying this chatbot for the python store index.
     *
     * @type {[number, number]|undefined}
     */
    id;
    isTyping = false;
    isProcessingAnswer = false;
    /** @type {number|undefined} */
    nextStepTimeout;
    script = fields.One("chatbot.script");
    currentStep = fields.One("ChatbotStep");
    steps = fields.Many("ChatbotStep");
    channel_id = fields.One("discuss.channel", { inverse: "chatbot" });
    tmpAnswer = "";
    typingMessage = this.computed(() => {
        if (this.isTyping && this.channel_id) {
            return this.store["mail.message"].insert({
                id: -0.1 - this.channel_id.id,
                thread: this.channel_id.thread,
                author_id: this.script.operator_partner_id,
            });
        }
        return undefined;
    });
    /**
     * @type {(message: import("models").Message) => Promise<void>}
     */
    _processAnswerDebounced = this.computed(() =>
        debounce(this._processAnswer, Chatbot.MULTILINE_STEP_DEBOUNCE_DELAY)
    );

    /**
     * Start the chatbot. Either from the beginning if the user just started the
     * session or from where we left off if the session was restored after a
     * page load.
     */
    async start() {
        if (this.completed) {
            return;
        }
        if (this.channel_id.isLastCommentFromVisitor()) {
            await this.processAnswer(this.channel_id.newestPersistentCommentOfAllMessages);
        }
        if (!this.currentStep?.expectAnswer || this.currentStep?.completed) {
            this._runUntilUserInputStep();
        }
    }

    stop() {
        clearTimeout(this.nextStepTimeout);
    }

    async restart() {
        if (!this.completed) {
            return;
        }
        const { store_data, message_id } = await rpc("/chatbot/restart", {
            channel_id: this.channel_id.id,
            chatbot_script_id: this.script.id,
        });
        this.store.insert(store_data);
        this.channel_id.messages.add(message_id);
        this.channel_id.livechat_end_dt = false;
        if (this.currentStep) {
            this.currentStep.isLast = false;
        }
    }

    /**
     * @param {import("models").Message} message
     */
    async processAnswer(message) {
        if (!message) {
            this.isProcessingAnswer = false;
            return;
        }
        if (
            this.channel_id.livechat_agent_history_ids.length ||
            this.channel_id.notEq(message.thread.channel) ||
            !this.currentStep?.expectAnswer
        ) {
            return;
        }
        if (this.currentStep.step_type === "free_input_multi") {
            await this._processAnswerDebounced(message);
        } else {
            await this._processAnswer(message);
        }
        this.isProcessingAnswer = false;
    }

    async _triggerNextStep() {
        if (this.currentStep) {
            await this._simulateTyping();
        }
        await this._goToNextStep();
        if (!this.currentStep || this.currentStep.completed || !this.channel_id) {
            return;
        }
        if (this.channel_id.isTransient) {
            // Channel is not persisted thus messages do not exist on the server,
            // create them now on the client side.
            this.currentStep.message = this.store["mail.message"].insert({
                id: this.store.getNextTemporaryId(),
                author_id: this.script.operator_partner_id,
                body: this.currentStep.scriptStep.message,
                thread: this.channel_id.thread,
            });
        }
        if (this.currentStep.message) {
            this.channel_id.messages.add(this.currentStep.message);
        }
    }

    get completed() {
        return (
            this.currentStep?.isLast ||
            this.currentStep?.operatorFoundEver ||
            this.channel_id.livechat_end_dt ||
            this.channel_id.livechat_agent_history_ids.length > 0
        );
    }

    get canRestart() {
        return this.currentStep?.isLast && !this.currentStep.operatorFoundEver;
    }

    /**
     * Go to the next step of the chatbot, fetch it if needed.
     */
    async _goToNextStep() {
        if (!this.channel_id) {
            return;
        }
        if (this.steps.at(-1)?.eq(this.currentStep)) {
            const dataRequest = this.store.DataResponse.createRequest();
            try {
                await rpc("/chatbot/step/trigger", {
                    channel_id: this.channel_id.id,
                    chatbot_script_id: this.script.id,
                    data_id: dataRequest.id,
                });
                await dataRequest._resultResolvers.promise;
                if (this.currentStep.isLast || !dataRequest.chatbot_step) {
                    return;
                }
                this.steps.push(dataRequest.chatbot_step);
            } catch (error) {
                if (
                    error instanceof ConnectionAbortedError ||
                    error instanceof ConnectionLostError ||
                    error instanceof RPCError
                ) {
                    if (!this.channel_id.chatbot_current_step_id) {
                        return;
                    }
                    this.channel_id.chatbotTriggerFailedError = error;
                } else {
                    throw error;
                }
            }
        } else {
            const nextStepIndex = this.steps.lastIndexOf(this.currentStep) + 1;
            this.currentStep = this.steps[nextStepIndex];
            this.currentStep.selectedAnswer = null;
            // The latch below only guards against stale server writes: replaying a
            // step is a client-side decision, no write can bring the answer back.
            this.currentStep.selectedAnswerEver = null;
            // Welcome steps are reused across sessions, reset their completion state.
            this.currentStep.completed = false;
        }
    }

    /**
     * Trigger chat bot steps recursively until the script is completed or a user
     * input is required.
     */
    async _runUntilUserInputStep() {
        await this._triggerNextStep();
        if (
            !this.currentStep ||
            this.completed ||
            (this.currentStep.expectAnswer && !this.currentStep.completed) ||
            this.channel_id.chatbotTriggerFailedError
        ) {
            return;
        }
        this.nextStepTimeout = browser.setTimeout(
            async () => this._runUntilUserInputStep(),
            Chatbot.TYPING_DELAY
        );
    }

    /**
     * Simulate the typing of the chatbot.
     */
    async _simulateTyping(duration = Chatbot.MESSAGE_DELAY) {
        this.isTyping = true;
        await new Promise((res) =>
            setTimeout(() => {
                this.isTyping = false;
                res();
            }, duration)
        );
    }

    async _processAnswer(message) {
        if (
            this.currentStep.step_type === "free_input_multi" &&
            this.channel_id.composer.composerText &&
            this.tmpAnswer !== this.channel_id.composer.composerText
        ) {
            return await this._delayThenProcessAnswerAgain(message);
        }
        this.tmpAnswer = "";
        let stepCompleted = true;
        if (["question_email", "question_phone"].includes(this.currentStep.step_type)) {
            stepCompleted = await this._processAnswerContactInfo();
        } else if (this.currentStep.step_type === "question_selection") {
            stepCompleted = await this._processAnswerQuestionSelection(message);
        }
        this.currentStep.completed = stepCompleted;
        if (this.currentStep.completed) {
            await this._runUntilUserInputStep();
        }
    }

    async _delayThenProcessAnswerAgain(message) {
        this.tmpAnswer = this.channel_id.composer.composerText;
        await Promise.resolve(); // Ensure that it's properly debounced when called again
        return this._processAnswerDebounced(message);
    }

    /**
     * Process the user answer for a question selection step.
     *
     * @param {import("models").Message} message Answer posted by the user.
     * @returns {Promise<boolean>} Whether the script is ready to go to the next step.
     */
    async _processAnswerQuestionSelection(message) {
        const answer = this.currentStep.selectedAnswerEver;
        if (!answer?.redirect_link) {
            return true;
        }
        let isRedirecting = false;
        if (answer.redirect_link && URL.canParse(answer.redirect_link, window.location.href)) {
            const url = new URL(window.location.href);
            const nextURL = new URL(answer.redirect_link, window.location.href);
            isRedirecting = url.pathname !== nextURL.pathname || url.origin !== nextURL.origin;
        }
        const redirects = JSON.parse(
            expirableStorage.getItem("im_livechat.chatbot_redirect") ?? "[]"
        );
        const targetURL = new URL(answer.redirect_link, window.location.origin);
        const redirectionAlreadyDone =
            targetURL.href === location.href || redirects.includes(message.id);
        redirects.push(message.id);
        const ONE_DAY_TTL = 60 * 60 * 24;
        expirableStorage.setItem(
            "im_livechat.chatbot_redirect",
            JSON.stringify([...new Set(redirects)]),
            ONE_DAY_TTL
        );
        if (!redirectionAlreadyDone) {
            this.redirect(answer.redirect_link);
        } else if (this.store.ui.isSmall()) {
            await this.store.chatHub.initPromise;
            this.channel_id.channel.chatWindow?.fold();
        }
        return redirectionAlreadyDone || !isRedirecting;
    }

    /** @param {string} url */
    redirect(url) {
        browser.open(url, "_blank");
    }

    /**
     * Process the user answer for a question email and question phone step.
     *
     * @returns {Promise<boolean>} Whether the script is ready to go to the next step.
     */
    async _processAnswerContactInfo() {
        const { success, data } = await rpc("/chatbot/step/validate_contact_info", {
            channel_id: this.channel_id.id,
        });
        this.store.insert(data);
        return success;
    }
}
Chatbot.register();
