import { RATING } from "@im_livechat/embed/common/livechat_service";
import { TranscriptSender } from "@im_livechat/core/common/transcript_sender";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, proxy, t, usePlugin, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { url } from "@web/core/utils/urls";
import { rpc } from "@web/core/network/rpc";

/**
 * @typedef {Object} Props
 * @property {Function} [onClickClose]
 * @property {import("models").Thread}
 * @extends {Component<Props, Env>}
 */
export class FeedbackPanel extends Component {
    static template = "im_livechat.FeedbackPanel";
    static components = { TranscriptSender };
    props = useProps({
        onClickClose: t.function().optional(),
        onClickNewSession: t.function(),
        thread: t.object(),
    });

    STEP = Object.freeze({
        RATING: "rating",
        THANKS: "thanks",
    });
    RATING = RATING;

    setup() {
        this.session = session;
        this.livechatService = useService("im_livechat.livechat");
        this.store = usePlugin(StorePlugin);
        this.state = proxy({
            step: this.STEP.RATING,
            rating: null,
            feedback: "",
        });
        this.url = url;
    }

    /**
     * @param {number} rating
     */
    select(rating) {
        this.state.rating = rating;
    }

    get allowNewSession() {
        return (
            this.store.livechat_rule?.action !== "hide_button" &&
            this.livechatService.options.channel_id
        );
    }

    onClickSendFeedback() {
        rpc("/im_livechat/feedback", {
            reason: this.state.feedback,
            rate: this.state.rating,
            channel_id: this.props.thread.id,
        });
        this.state.step = this.STEP.THANKS;
        const link = this.livechatService.options.review_link;
        if (this.state.rating === this.RATING.GOOD && link) {
            window.open(link, "_blank", "noopener");
        }
    }
}
