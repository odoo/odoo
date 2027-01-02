import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { renderToElement } from "@web/core/utils/render";
import { Interaction } from "@web/public/interaction";

/**
 * Participant page of a Live Q&A survey: send questions, upvote them, and follow
 * the answers live through the bus (see survey.survey._qanda_notify).
 */
export class SurveyQanda extends Interaction {
    static selector = ".o_survey_qanda";

    dynamicContent = {
        _root: { "t-on-click": this.onRootClick },
        ".o_survey_qanda_form": {
            "t-on-submit.prevent": this.onSubmit,
            "t-att-class": () => ({ "d-none": this.isClosed }),
        },
        ".o_survey_qanda_add": { "t-on-click": this.onAddQuestion },
        ".o_survey_qanda_send": { "t-att-disabled": () => this.isSending },
        ".o_survey_qanda_form .o_survey_qanda_feedback": {
            "t-att-class": () => ({
                "d-none": !this.feedback,
                "text-success": !this.feedbackIsError,
                "text-danger": this.feedbackIsError,
            }),
            "t-out": () => this.feedback,
        },
        ".o_survey_qanda_closed": { "t-att-class": () => ({ "d-none": !this.isClosed }) },
    };

    setup() {
        this.surveyToken = this.el.dataset.surveyToken;
        this.answerToken = this.el.dataset.answerToken;
        this.isSending = false;
        this.isClosed = !this.el.querySelector(".o_survey_qanda_form");
        this.feedback = "";
        this.feedbackIsError = false;
    }

    willStart() {
        const busService = this.services.bus_service;
        busService.addChannel(this.surveyToken);
        const unsubscribes = [
            busService.subscribe("survey_qanda_question_update", this.onQuestionUpdate.bind(this)),
            busService.subscribe("survey_qanda_vote", this.onVote.bind(this)),
            busService.subscribe("end_session", this.onEndSession.bind(this)),
        ];
        this.registerCleanup(() => {
            for (const unsubscribe of unsubscribes) {
                unsubscribe();
            }
            busService.deleteChannel(this.surveyToken);
        });
    }

    onAddQuestion() {
        const inputsEl = this.el.querySelector(".o_survey_qanda_inputs");
        const textareaEl = inputsEl.querySelector(".o_survey_qanda_input").cloneNode();
        textareaEl.value = "";
        this.insert(textareaEl, inputsEl);
        textareaEl.focus();
    }

    async onSubmit() {
        const inputEls = [...this.el.querySelectorAll(".o_survey_qanda_input")];
        const bodies = inputEls.map((inputEl) => inputEl.value.trim()).filter(Boolean);
        if (!bodies.length || this.isSending) {
            return;
        }
        this.isSending = true;
        let result;
        try {
            result = await this.waitFor(
                rpc(`/survey/qanda/submit/${this.surveyToken}/${this.answerToken}`, {
                    bodies,
                    author_name: this.el.querySelector(".o_survey_qanda_author").value,
                })
            );
        } finally {
            this.isSending = false;
        }
        if (result.error) {
            this.isClosed = result.error === "session_closed";
            this.setFeedback(this.getErrorMessage(result.error), true);
            return;
        }
        this.setFeedback(_t("Thanks! Your question has been sent."));
        this.protectSyncAfterAsync(() => {
            for (const [index, inputEl] of inputEls.entries()) {
                if (index) {
                    inputEl.remove();
                } else {
                    inputEl.value = "";
                }
            }
            // the bus sends them too, possibly first: applyQuestionUpdate dedupes by id
            for (const question of result.questions) {
                this.applyQuestionUpdate(question);
            }
        })();
    }

    async onRootClick(ev) {
        const voteEl = ev.target.closest(".o_survey_qanda_vote");
        if (!voteEl || this.isClosed) {
            return;
        }
        const cardEl = voteEl.closest(".o_survey_qanda_card");
        const result = await this.waitFor(
            rpc(`/survey/qanda/vote/${this.surveyToken}/${this.answerToken}`, {
                question_id: parseInt(cardEl.dataset.questionId),
                vote: !this.isVoted(cardEl),
            })
        );
        if (result.error) {
            return;
        }
        this.protectSyncAfterAsync(() => {
            this.setVoted(voteEl, result.voted);
            this.setVoteCount(cardEl, result.vote_count);
        })();
    }

    /**
     * A question was sent, edited, answered or deleted ("retracted").
     */
    onQuestionUpdate(question) {
        this.protectSyncAfterAsync(() => this.applyQuestionUpdate(question))();
    }

    applyQuestionUpdate(question) {
        const cardEl = this.getCardEl(question.id);
        if (question.state === "retracted") {
            cardEl?.remove();
            return;
        }
        const newCardEl = this.renderCard(question);
        if (cardEl) {
            this.setVoted(newCardEl.querySelector(".o_survey_qanda_vote"), this.isVoted(cardEl));
            cardEl.replaceWith(newCardEl);
            return;
        }
        this.insert(newCardEl, this.el.querySelector(".o_survey_qanda_list"));
    }

    onVote({ id, vote_count }) {
        this.protectSyncAfterAsync(() => {
            const cardEl = this.getCardEl(id);
            if (cardEl) {
                this.setVoteCount(cardEl, vote_count);
            }
        })();
    }

    onEndSession() {
        this.isClosed = true;
        this.updateContent();
    }

    // Tools
    // -------------------------------------------------------------------------

    getCardEl(questionId) {
        return this.el.querySelector(`.o_survey_qanda_card[data-question-id="${parseInt(questionId)}"]`);
    }

    getErrorMessage(error) {
        if (error === "session_closed") {
            return _t("This Q&A is closed.");
        }
        if (error === "question_empty") {
            return _t("Please write a question first.");
        }
        return _t("Your question could not be sent, please reload the page.");
    }

    isVoted(cardEl) {
        return cardEl.querySelector(".o_survey_qanda_vote")?.getAttribute("aria-pressed") === "true";
    }

    renderCard(question) {
        return renderToElement("survey.QandaQuestionCard", { question });
    }

    setFeedback(message, isError = false) {
        this.feedback = message;
        this.feedbackIsError = isError;
    }

    setVoted(voteEl, voted) {
        if (!voteEl) {
            return;
        }
        voteEl.setAttribute("aria-pressed", voted ? "true" : "false");
        voteEl.classList.toggle("btn-primary", voted);
        voteEl.classList.toggle("btn-outline-primary", !voted);
    }

    setVoteCount(cardEl, voteCount) {
        cardEl.dataset.voteCount = voteCount;
        const countEl = cardEl.querySelector(".o_survey_qanda_vote_count");
        if (countEl) {
            countEl.textContent = voteCount;
        }
    }
}

registry.category("public.interactions").add("survey.SurveyQanda", SurveyQanda);
