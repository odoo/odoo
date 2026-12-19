import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { startInteractions, setupInteractionWhiteList } from "@web/../tests/public/helpers";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { redirect } from "@web/core/utils/urls";

setupInteractionWhiteList(["website_forum.answer_link"]);
describe.current.tags("interaction_dev");

const answersPage = `
    <div id="wrapwrap">
        <section class="o_wforum_answers" data-forum-id="1" data-question-id="2">
            <a id="answer-3"/>
        </section>
    </div>
`;

let answerUrls;
beforeEach(() => {
    answerUrls = {};
    patchWithCleanup(location, { replace: (url) => expect.step(`replace ${url}`) });
    onRpc("/forum/1/2/answer_url", async (request) => {
        const { params } = await request.json();
        expect.step(`answer_url ${params.answer_id}`);
        return answerUrls[params.answer_id] || false;
    });
});

test("goes to the page showing an answer missing from the page", async () => {
    answerUrls[45] = "/forum/1/2/page/3#answer-45";
    redirect("/forum/1/2#answer-45");
    await startInteractions(answersPage);
    expect.verifySteps(["answer_url 45", "replace /forum/1/2/page/3#answer-45"]);
});

test("does nothing when the answer is on the page", async () => {
    redirect("/forum/1/2#answer-3");
    const { core } = await startInteractions(answersPage);
    expect(core.interactions).toHaveLength(1);
    expect.verifySteps([]);
});

test("stays on the page when the user cannot see the answer", async () => {
    redirect("/forum/1/2#answer-45");
    await startInteractions(answersPage);
    expect.verifySteps(["answer_url 45"]);
});

test("does not reload the page it would go to", async () => {
    answerUrls[45] = "/forum/1/2#answer-45";
    redirect("/forum/1/2#answer-45");
    await startInteractions(answersPage);
    expect.verifySteps(["answer_url 45"]);
});
