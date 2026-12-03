import { Component, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const QUESTION_FIELDS = ["body", "author_name", "answer", "state", "vote_count"];

/**
 * Board of a Live Q&A survey: the host answers the audience questions and picks
 * the one shown on the presenter screen.
 */
export class QandaBoard extends Component {
    static template = "survey.QandaBoard";

    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.busService = useService("bus_service");
        this.surveyId = this.props.action.params?.survey_id || this.props.action.context.active_id;
        this.state = proxy({
            survey: {},
            questions: {},
            drafts: {},
        });
        this.unsubscribes = [];

        onWillStart(async () => {
            await Promise.all([this.loadSurvey(), this.loadQuestions()]);
            this.busService.addChannel(this.state.survey.access_token);
            this.unsubscribes = [
                this.busService.subscribe("survey_qanda_question_update", this.onQuestionUpdate.bind(this)),
                this.busService.subscribe("survey_qanda_vote", this.onVote.bind(this)),
                this.busService.subscribe("survey_qanda_display", this.onDisplay.bind(this)),
            ];
        });
        onWillUnmount(() => {
            for (const unsubscribe of this.unsubscribes) {
                unsubscribe();
            }
            this.busService.deleteChannel(this.state.survey.access_token);
        });
    }

    //#region Data

    async loadSurvey() {
        const [survey] = await this.orm.read(
            "survey.survey",
            [this.surveyId],
            ["title", "access_token", "session_code", "session_link", "session_state", "qanda_displayed_question_id"]
        );
        this.state.survey = survey;
    }

    async loadQuestions() {
        const questions = await this.orm.searchRead(
            "survey.audience.question",
            [["survey_id", "=", this.surveyId]],
            QUESTION_FIELDS
        );
        this.state.questions = Object.fromEntries(questions.map((question) => [question.id, question]));
    }

    getDisplayedQuestionId() {
        return this.state.survey.qanda_displayed_question_id?.id || false;
    }

    getColumns() {
        const questions = Object.values(this.state.questions).sort(
            (a, b) => b.vote_count - a.vote_count || a.id - b.id
        );
        return [
            {
                key: "pending",
                title: _t("To Answer"),
                questions: questions.filter((question) => question.state === "pending"),
            },
            {
                key: "answered",
                title: _t("Answered"),
                questions: questions.filter((question) => question.state === "answered"),
            },
        ];
    }

    //#endregion
    //#region Bus

    onQuestionUpdate(question) {
        if (question.state === "retracted") {
            delete this.state.questions[question.id];
            return;
        }
        this.state.questions[question.id] = { ...this.state.questions[question.id], ...question };
    }

    onVote({ id, vote_count }) {
        if (this.state.questions[id]) {
            this.state.questions[id].vote_count = vote_count;
        }
    }

    onDisplay(question) {
        this.state.survey.qanda_displayed_question_id = question.id ? { id: question.id } : false;
    }

    //#endregion
    //#region Actions

    /**
     * The new state is applied locally rather than waiting for the bus: our own
     * action must show up even when the websocket is down.
     */
    async onShowOnScreen(question) {
        await this.orm.call("survey.audience.question", "action_show_on_screen", [[question.id]]);
        this.state.survey.qanda_displayed_question_id = { id: question.id };
    }

    async onHideFromScreen() {
        await this.orm.call("survey.survey", "action_qanda_hide_question", [[this.surveyId]]);
        this.state.survey.qanda_displayed_question_id = false;
    }

    async onAnswer(question) {
        const answer = (this.state.drafts[question.id] ?? question.answer ?? "").trim();
        if (!answer) {
            this.notification.add(_t("Write an answer first."), { type: "warning" });
            return;
        }
        await this.orm.call("survey.audience.question", "action_answer", [[question.id], answer]);
        Object.assign(question, { answer, state: "answered" });
        delete this.state.drafts[question.id];
    }

    //#endregion
}

registry.category("actions").add("survey_qanda_board", QandaBoard);
