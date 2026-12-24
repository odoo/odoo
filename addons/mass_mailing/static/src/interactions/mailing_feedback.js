import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";

export class MailingFeedback extends Interaction {
    static selector = "#o_mailing_subscription_feedback:not([data-preview])";
    dynamicContent = {
        form: {
            "t-on-submit.prevent": this.onSubmit,
            "t-att-class": () => ({ "d-none": this.status === "sent" }),
        },
        "input[name='opt_out_reason_id']": { "t-on-change": this.onReasonChange },
        textarea: { "t-att-class": () => ({ "d-none": !this.isFeedbackAsked }) },
        "#button_feedback": {
            "t-att-disabled": () => !this.optOutReasonId || this.status === "sending",
        },
        ".o_mailing_portal_error": {
            "t-att-class": () => ({ "d-none": this.status !== "error" }),
        },
        "#o_mailing_subscription_feedback_info": {
            "t-att-class": () => ({ "d-none": this.status !== "sent" }),
        },
    };

    setup() {
        this.isFeedbackAsked = false;
        this.optOutReasonId = false;
        this.status = "idle";
    }

    onReasonChange(ev) {
        this.optOutReasonId = parseInt(ev.currentTarget.value);
        this.isFeedbackAsked = "isFeedback" in ev.currentTarget.dataset;
    }

    async onSubmit() {
        this.status = "sending";
        const { documentId, email, hashToken, lastAction, mailingId } = this.el.dataset;
        const result = await this.waitFor(
            rpc("/mailing/feedback", {
                document_id: parseInt(documentId) || null,
                email,
                feedback: this.isFeedbackAsked ? this.el.querySelector("textarea").value : "",
                hash_token: hashToken,
                last_action: lastAction,
                mailing_id: parseInt(mailingId) || null,
                opt_out_reason_id: this.optOutReasonId,
            }).catch(() => "error")
        );
        this.status = result === true ? "sent" : "error";
    }
}

registry.category("public.interactions").add("mass_mailing.mailing_feedback", MailingFeedback);
