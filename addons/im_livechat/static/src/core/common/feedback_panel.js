import { TranscriptSender } from "@im_livechat/core/common/transcript_sender";

import { Component, proxy, t, useProps } from "@odoo/owl";

import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { url } from "@web/core/utils/urls";

export const RATING = Object.freeze({
    GOOD: 5,
    OK: 3,
    BAD: 1,
});

/**
 * Rating and feedback asked to the visitor of an ended live chat. Shared by the
 * live chat widget and the public Discuss page.
 */
export class FeedbackPanel extends Component {
    static template = "im_livechat.FeedbackPanel";
    static components = { TranscriptSender };
    props = useProps({
        onClickClose: t.function().optional(),
        /** Only the widget can start a new session. */
        onClickNewSession: t.function().optional(),
        thread: t.object(),
    });

    STEP = Object.freeze({
        RATING: "rating",
        THANKS: "thanks",
    });
    RATING = RATING;

    setup() {
        this.store = useService("mail.store");
        this.state = proxy({
            step: this.STEP.RATING,
            rating: null,
            feedback: "",
        });
        this.url = url;
    }

    /**
     * The session keeps its first rating, which can come from another tab:
     * show the thanks step as soon as the session is rated.
     */
    currentStep() {
        return this.props.thread.channel?.livechat_rating ? this.STEP.THANKS : this.state.step;
    }

    /**
     * @param {number} rating
     */
    select(rating) {
        this.state.rating = rating;
    }

    onClickSendFeedback() {
        const channel = this.props.thread.channel;
        // The server ignores a second rating: only open the review link for the
        // first one. The link is opened from the click itself so that browsers do
        // not block it as a popup.
        const isFirstRating = !channel.livechat_rating;
        rpc("/im_livechat/feedback", {
            reason: this.state.feedback,
            rate: this.state.rating,
            channel_id: channel.id,
        });
        this.state.step = this.STEP.THANKS;
        const link = channel.livechat_channel_id?.review_link;
        if (isFirstRating && this.state.rating === this.RATING.GOOD && link) {
            window.open(link, "_blank", "noopener");
        }
    }
}
