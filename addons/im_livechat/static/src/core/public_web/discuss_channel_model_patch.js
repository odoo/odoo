import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";
import { fields } from "@mail/model/misc";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { LivechatLeaveDialog } from "./livechat_leave_dialog";

/** @type {import("models").DiscussChannel} */
const discussChannelPatch = {
    setup() {
        super.setup(...arguments);
        this.appAsLivechats = fields.One("DiscussApp", {
            compute() {
                return this.channel_type === "livechat" ? this.store.discuss : null;
            },
        });
        this.shadowedBySelf = 0;
        /** Whether Discuss shows the feedback panel instead of the conversation. */
        this.isLivechatFeedbackPanelOpen = false;
    },
    get autoOpenChatWindowOnNewMessage() {
        return (
            (this.channel_type === "livechat" &&
                !this.store.chatHub.compact &&
                this.self_member_id) ||
            super.autoOpenChatWindowOnNewMessage
        );
    },

    get inChathubOnNewMessage() {
        if (this.channel_type === "livechat") {
            return Boolean(this.channel.self_member_id);
        }
        return super.inChathubOnNewMessage;
    },

    get livechatStatusLabel() {
        if (this.livechat_end_dt) {
            return _t("Conversation has ended");
        }
        if (this.livechat_status === "need_help") {
            return _t("Looking for help");
        }
        return _t("In progress");
    },
    get matchesSelfExpertise() {
        return (
            this.store.self_user &&
            this.livechat_expertise_ids.some((expertise) =>
                expertise.in(this.store.self_user.livechat_expertise_ids)
            )
        );
    },
    get shouldSubscribeToBusChannel() {
        return super.shouldSubscribeToBusChannel || Boolean(this.shadowedBySelf);
    },
    /** @param {"in_progress"|"need_help"} status */
    updateLivechatStatus(status) {
        if (this.livechat_status === status) {
            return;
        }
        rpc("/im_livechat/session/update_status", { channel_id: this.id, livechat_status: status });
    },
    get allowedToLeaveChannelTypes() {
        return [...super.allowedToLeaveChannelTypes, "livechat"];
    },
    computeCorrespondent() {
        const correspondent = super.computeCorrespondent();
        if (this.channel_type === "livechat" && !correspondent) {
            return this.livechatVisitorMember;
        }
        return correspondent;
    },
    get computedCorrespondents() {
        return super.computedCorrespondents.filter(
            (correspondent) => correspondent.livechat_member_type !== "bot"
        );
    },
    async leaveChannel() {
        if (
            this.channel_type === "livechat" &&
            this.self_member_id?.livechat_member_type === "visitor"
        ) {
            // A visitor ends the session instead of leaving it, so that they
            // keep the conversation. Leaving an ended one removes it from their
            // list, which deserves a confirmation.
            if (this.livechat_end_dt) {
                this.store.env.services.dialog.add(ConfirmationDialog, {
                    body: _t(
                        "This conversation will be removed from your list and you will not be able to read it again. Do you want to continue?"
                    ),
                    confirmLabel: _t("Remove conversation"),
                    confirm: () => super.leaveChannel(...arguments),
                    cancel: () => {},
                });
            } else {
                this.store.env.services.dialog.add(LivechatLeaveDialog, {
                    channel: this,
                    onConfirm: () => this.endLivechatAsVisitorInDiscuss(),
                });
            }
            return;
        }
        if (this.livechatShouldAskLeaveConfirmation) {
            this.store.env.services.dialog.add(LivechatLeaveDialog, {
                channel: this,
                onConfirm: async () => await super.leaveChannel(...arguments),
            });
        } else {
            await super.leaveChannel(...arguments);
        }
    },
    async endLivechatAsVisitorInDiscuss() {
        await this.endLivechatAsVisitor();
        // The end date comes through the bus, possibly after the RPC returned:
        // do not wait for it to ask for feedback.
        if (!this.livechat_rating) {
            this.isLivechatFeedbackPanelOpen = true;
        }
        if (this.notEq(this.store.discuss.thread?.channel)) {
            this.setAsDiscussThread();
        }
    },
    get composerHidden() {
        if (this.isLivechatBotInCharge && this.self_member_id?.livechat_member_type === "visitor") {
            // Only the live chat widget runs the chatbot script.
            return true;
        }
        return super.composerHidden;
    },
    get composerHiddenText() {
        if (this.isLivechatBotInCharge && this.self_member_id?.livechat_member_type === "visitor") {
            return _t("Our chatbot is waiting for your answer on the website.");
        }
        return super.composerHiddenText;
    },
    showThreadIcon(...args) {
        if (this.self_member_id?.livechat_member_type === "visitor") {
            return false;
        }
        return (
            (this.channel_type === "livechat" && this.correspondent) ||
            super.showThreadIcon(...args)
        );
    },
};
patch(DiscussChannel.prototype, discussChannelPatch);
