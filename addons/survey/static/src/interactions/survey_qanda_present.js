import { registry } from "@web/core/registry";
import { renderToElement } from "@web/core/utils/render";
import { Interaction } from "@web/public/interaction";

/**
 * Presenter screen of a Live Q&A: the question the host put in the spotlight, then
 * the other questions by votes, live through the bus (see survey.survey._qanda_notify).
 */
export class SurveyQandaPresent extends Interaction {
    static selector = ".o_survey_qanda_present";

    setup() {
        this.surveyToken = this.el.dataset.surveyToken;
        this.questions = new Map(
            JSON.parse(this.el.dataset.questions || "[]").map((question) => [question.id, question])
        );
        this.displayedQuestionId = parseInt(this.el.dataset.displayedQuestionId) || false;
        this.boardEl = this.el.querySelector(".o_survey_qanda_present_board");
    }

    willStart() {
        const busService = this.services.bus_service;
        busService.addChannel(this.surveyToken);
        const unsubscribes = [
            busService.subscribe("survey_qanda_question_update", this.onQuestionUpdate.bind(this)),
            busService.subscribe("survey_qanda_vote", this.onVote.bind(this)),
            busService.subscribe("survey_qanda_display", this.onDisplay.bind(this)),
        ];
        this.registerCleanup(() => {
            for (const unsubscribe of unsubscribes) {
                unsubscribe();
            }
            busService.deleteChannel(this.surveyToken);
        });
    }

    start() {
        this.renderBoard();
    }

    onQuestionUpdate(question) {
        if (question.state === "retracted") {
            this.questions.delete(question.id);
            if (this.displayedQuestionId === question.id) {
                this.displayedQuestionId = false;
            }
        } else {
            this.questions.set(question.id, question);
        }
        this.protectSyncAfterAsync(() => this.renderBoard())();
    }

    onVote({ id, vote_count }) {
        const question = this.questions.get(id);
        if (question) {
            question.vote_count = vote_count;
            this.protectSyncAfterAsync(() => this.renderBoard())();
        }
    }

    onDisplay(question) {
        this.displayedQuestionId = question.id || false;
        if (question.id) {
            this.questions.set(question.id, question);
        }
        this.protectSyncAfterAsync(() => this.renderBoard())();
    }

    renderBoard() {
        const spotlight = this.questions.get(this.displayedQuestionId) || false;
        const questions = [...this.questions.values()]
            .filter((question) => question.id !== this.displayedQuestionId)
            .sort((a, b) => b.vote_count - a.vote_count || a.id - b.id);
        this.boardEl.replaceChildren(
            renderToElement("survey.QandaPresentBoard", { spotlight, questions })
        );
    }
}

registry.category("public.interactions").add("survey.SurveyQandaPresent", SurveyQandaPresent);
