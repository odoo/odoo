import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click } from "@odoo/hoot-dom";

import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList("survey.SurveyForm");

describe.current.tags("interaction_dev");

test("potentially last question: the selected answer decides between submit and auto-submit", async () => {
    // Rendered as when arriving via "previous" with the triggering answer selected: the button reads "Continue".
    // Answer 1 (581) and Answer 2 (5814, triggering): ids chosen so that 581 is a substring of the serialized "[5814]".
    await startInteractions(`
        <div class="o_survey_background"></div>
        <div class="o_survey_navigation_wrapper">
            <button type="submit" class="o_survey_navigation_submit" value="previous"><i class="oi oi-chevron-left"></i></button>
            <button type="submit" class="o_survey_navigation_submit" value="next"><i class="oi oi-chevron-right"></i></button>
        </div>
        <div class="o_survey_form">
            <form class="o_survey-fill-form" data-survey-token="survey_token" data-answer-token="answer_token"
                data-users-can-go-back="True" data-questions-layout="page_per_question"
                data-triggered-questions-by-answer="{}" data-triggering-answers-by-question="{}" data-selected-answers="[5814]">
                <div class="o_survey_form_content_data d-none" data-survey-last-triggering-answers="[5814]"></div>
                <div class="js_question-wrapper" id="1">
                    <div class="o_survey_form_choice" data-question-type="simple_choice_radio" data-name="1">
                        <label><input type="radio" class="o_survey_form_choice_item" name="1" value="581"/>Answer 1</label>
                        <label><input type="radio" class="o_survey_form_choice_item o_survey_form_choice_item_selected" name="1" value="5814" checked="checked"/>Answer 2</label>
                    </div>
                </div>
                <button type="submit" class="btn btn-primary" value="next">Continue</button>
            </form>
        </div>
    `);
    onRpc("/survey/submit/survey_token/answer_token", () => {
        expect.step("submit");
        return new Promise(() => {});
    });

    await click("input[value='581']");
    expect(".o_survey_form button[type=submit]").toHaveValue("finish");
    expect(".o_survey_form button[type=submit]").toHaveText("Submit");
    expect(".o_survey_navigation_submit:last-child").toHaveValue("finish");
    expect(".o_survey_navigation_submit:first-child").toHaveValue("previous");
    await animationFrame();
    expect.verifySteps([]);

    await click("input[value='5814']");
    expect(".o_survey_form button[type=submit]").toHaveValue("next");
    expect(".o_survey_navigation_submit:last-child").toHaveValue("next");
    await expect.waitForSteps(["submit"]);
});
