import { location } from "@web/core/browser/browser";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

/**
 * Links to an answer used to open the question page scrolled to the answer.
 * Now that the answers are paginated, such a link opens the first page: go to
 * the page showing the answer.
 */
export class ForumAnswerLink extends Interaction {
    static selector = ".o_wforum_answers";

    async willStart() {
        const answerId = location.hash.match(/^#answer-(\d+)$/)?.[1];
        if (!answerId || document.getElementById(`answer-${answerId}`)) {
            return;
        }
        const { forumId, questionId } = this.el.dataset;
        const url = await this.waitFor(
            rpc(`/forum/${forumId}/${questionId}/answer_url`, { answer_id: parseInt(answerId) })
        );
        if (url && new URL(url, location.origin).pathname !== location.pathname) {
            location.replace(url);
        }
    }
}

registry.category("public.interactions").add("website_forum.answer_link", ForumAnswerLink);
