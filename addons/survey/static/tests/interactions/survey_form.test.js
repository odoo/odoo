import { describe, expect, test } from "@odoo/hoot";
import { click, queryAll } from "@odoo/hoot-dom";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList("survey.SurveyForm");

describe.current.tags("interaction_dev");

function choiceQuestion(id, answerIds, hidden) {
    return `
        <div class="o_survey_question ${hidden ? "d-none" : ""}" id="${id}" data-required="True">
            <h2>Q${id}</h2>
            <div class="o_survey_form_choice" data-name="${id}" data-question-type="simple_choice_radio">
                ${answerIds
                    .map(
                        (answerId) => `
                            <label for="${id}_${answerId}" class="o_survey_choice_btn">
                                <input id="${id}_${answerId}" type="radio" value="${answerId}"
                                    class="o_survey_form_choice_item" name="${id}"/>
                                <span>Answer ${answerId}</span>
                            </label>`
                    )
                    .join("")}
            </div>
        </div>`;
}

function numericalQuestion(id, hidden) {
    return `
        <div class="o_survey_question ${hidden ? "d-none" : ""}" id="${id}" data-required="True">
            <h2>Q${id}</h2>
            <input type="number" name="${id}" data-question-type="numerical_box"/>
        </div>`;
}

function surveyForm({
    layout,
    triggeredByAnswer,
    triggeringByQuestion,
    selectedAnswers,
    questions,
}) {
    return `
        <div class="o_survey_background"></div>
        <div class="o_survey_form">
            <form class="o_survey-fill-form" data-scoring-type="no_scoring" data-survey-token="survey"
                data-answer-token="answer" data-users-can-go-back="True" data-questions-layout="${layout}"
                data-triggered-questions-by-answer='${JSON.stringify(triggeredByAnswer)}'
                data-triggering-answers-by-question='${JSON.stringify(triggeringByQuestion)}'
                data-selected-answers='${JSON.stringify(selectedAnswers)}'>
                <div class="o_survey_form_content">
                    <div class="o_survey_form_content_data d-none"></div>
                    ${questions}
                    <button type="submit" value="finish" class="btn btn-primary">Submit</button>
                </div>
            </form>
        </div>`;
}

function visibleQuestions() {
    return queryAll(".o_survey_question:not(.d-none)").map((el) => el.id);
}

test("chained conditional questions are hidden and not required", async () => {
    await startInteractions(
        surveyForm({
            layout: "one_page",
            triggeredByAnswer: { 11: [2, 4], 13: [3], 21: [3] },
            triggeringByQuestion: { 2: [11], 3: [13, 21], 4: [11] },
            selectedAnswers: [],
            questions:
                choiceQuestion(1, [11, 12, 13]) +
                choiceQuestion(2, [21, 22], true) +
                choiceQuestion(3, [31, 32], true) +
                numericalQuestion(4, true),
        })
    );
    onRpc("/survey/submit/survey/answer", async (request) => {
        const { params } = JSON.parse(new TextDecoder().decode(await request.arrayBuffer()));
        expect.step(params);
        return [{}, { survey_content: "<p class='o_survey_finished'>Thank you!</p>" }];
    });

    await click("input[value='11']");
    expect(visibleQuestions()).toEqual(["1", "2", "4"]);
    await click("input[value='21']");
    expect(visibleQuestions()).toEqual(["1", "2", "3", "4"]);
    await click("input[value='31']");
    await click("input[value='13']");
    expect(visibleQuestions()).toEqual(["1", "3"]);
    await click("input[value='12']");
    expect(visibleQuestions()).toEqual(["1"]);
    expect("input:checked").toHaveCount(1);

    await click("button[value='finish']");
    await expect.waitForSteps([{ 1: "12", 4: "" }]);
});

test("conditional question triggered by an answer of a previous page", async () => {
    await startInteractions(
        surveyForm({
            layout: "page_per_section",
            triggeredByAnswer: { 1: [3], 21: [3] },
            triggeringByQuestion: { 3: [1, 21] },
            selectedAnswers: [1],
            questions: choiceQuestion(2, [21, 22]) + numericalQuestion(3),
        })
    );
    await click("input[value='21']");
    await click("input[value='22']");
    expect(visibleQuestions()).toEqual(["2", "3"]);
});
