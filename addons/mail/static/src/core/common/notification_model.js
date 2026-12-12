import { fields, Record } from "@mail/model/export";

import { _t } from "@web/core/l10n/translation";

export class Notification extends Record {
    static _name = "mail.notification";

    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.mail_message_id],
            (mail_message_id) => {
                if (!mail_message_id) {
                    this.delete();
                }
            },
            { immediate: true, initialRun: false }
        );
        this.onChange(
            function computeFailure() {
                const thread = this.mail_message_id?.thread;
                if (!this.mail_message_id?.isSelfAuthored) {
                    return [false];
                }
                const failure = this.store.Failure.records
                    .values()
                    .find(
                        (f) =>
                            f.resModel === thread?.model &&
                            f.type === this.notification_type &&
                            (f.resModel !== "discuss.channel" || f.resIds.has(thread?.id))
                    );
                return [true, this.isFailure, failure];
            },
            function onChangeFailure(isSelfAuthored, isFailure, failure) {
                if (!isSelfAuthored) {
                    this.failure = undefined;
                    return;
                }
                this.failure = isFailure
                    ? failure ??
                      this.store.Failure.insert({ id: this.store.Failure.nextId.value++ })
                    : false;
            },
            { immediate: true }
        );
    }

    /** @type {number} */
    id;
    mail_message_id = fields.One("mail.message");
    /** @type {string} */
    notification_status;
    /** @type {string} */
    notification_type;
    // a duplicate shares its address with a notification that is sent instead
    isSent = this.computed(
        () => this.notification_status === "sent" || this.failure_type === "mail_dup"
    );
    isUndelivered = this.computed(
        () => this.isFailure || ["mail_bl", "mail_optout"].includes(this.failure_type)
    );
    mail_email_address;
    failure = fields.One("Failure", { inverse: "notifications" });
    /** @type {string} */
    failure_type;
    get failureMessage() {
        switch (this.failure_type) {
            case "mail_smtp":
                return _t("Connection failed");
            case "mail_bounce":
                return _t("Bounce");
            case "mail_email_invalid":
                return _t("Invalid email address");
            case "mail_email_missing":
                return _t("Missing email address");
            case "mail_from_invalid":
                return _t("Invalid from address");
            case "mail_from_missing":
                return _t("Missing from address");
            case "mail_spam":
                return _t("Detected As Spam");
            default:
                return _t("Exception");
        }
    }
    res_partner_id = fields.One("res.partner");

    /**
     * Get the translate string of the failure type only
     * when it corresponds to a failure type
     * that is automatically cancelled before sending.
     *
     */
    get autoCanceledFailureType() {
        switch (this.failure_type) {
            case "mail_bl":
                return _t("Blacklisted Address");
            case "mail_dup":
                return _t("Duplicated Email");
            case "mail_optout":
                return _t("Opted Out");
        }
        return "";
    }

    deliveryMessage() {
        switch (this.notification_type) {
            case "email":
                return _t("Delivered via email");
            case "inbox":
                return _t("Delivered via Odoo");
        }
        return _t("Delivered");
    }

    get isFailure() {
        return ["exception", "bounce"].includes(this.notification_status);
    }

    get icon() {
        return this.isFailure ? "cancel" : "mail";
    }

    get iconClass() {
        return this.isFailure ? "oi-filled" : "";
    }

    get label() {
        return "";
    }

    get isFollowerNotification() {
        return (
            this.res_partner_id &&
            this.mail_message_id.thread.followers.some(
                (follower) => follower.partner_id.id === this.res_partner_id.id
            )
        );
    }

    get statusIcon() {
        switch (this.notification_status) {
            case "process":
                return "hourglass_bottom";
            case "pending":
                return "send";
            case "sent":
                return "check";
            case "bounce":
                return "priority_high";
            case "exception":
                return "cancel";
            case "ready":
                return "send";
            case "canceled":
                if (this.autoCanceledFailureType) {
                    return "close";
                }
                return "delete";
        }
        return "";
    }

    get statusClass() {
        return this.notification_status === "exception" ? "text-danger oi-filled" : "";
    }

    get statusTitle() {
        switch (this.notification_status) {
            case "process":
                return _t("Processing");
            case "pending":
                return _t("Sent");
            case "sent":
                return _t("Delivered");
            case "bounce":
                return _t("Bounced");
            case "exception":
                return _t("Error");
            case "ready":
                return _t("Queued");
            case "canceled":
                return this.autoCanceledFailureType || _t("Cancelled");
        }
        return "";
    }
}

Notification.register();
