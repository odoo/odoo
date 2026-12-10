import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";
import { fields } from "@mail/model/misc";
import { convertBrToLineBreak } from "@mail/utils/common/format";

import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";
import { url } from "@web/core/utils/urls";

const { DateTime } = luxon;

/** @type {import("models").DiscussChannel} */
const discussChannelPatch = {
    setup() {
        super.setup(...arguments);
        this.chatbot = fields.One("Chatbot", { inverse: "channel_id" });
        this.chatbot_message_ids = fields.Many("chatbot.message", {
            inverse: "discuss_channel_id",
        });
        this.sortedChatbotMessages = this.computedShallowEqual(() =>
            [...this.chatbot_message_ids].sort((a, b) => a.id - b.id)
        );
        this.chatbot_current_step_id = fields.One("chatbot.script.step");
        this.onChange(
            () => [this.chatbot_current_step_id],
            function onChangeChatbotCurrentStep(chatbotCurrentStep) {
                if (this.chatbot && !chatbotCurrentStep) {
                    this.chatbotTriggerFailedError = null;
                    this.chatbot.stop();
                }
            },
            { immediate: true }
        );
        this.country_id = fields.One("res.country");
        this.livechat_agent_history_ids = fields.Many("im_livechat.channel.member.history", {
            inverse: "channelAsAgentHistory",
        });
        this.livechat_bot_history_ids = fields.Many("im_livechat.channel.member.history", {
            inverse: "channelAsBotHistory",
        });
        this.livechat_channel_id = fields.One("im_livechat.channel", { inverse: "channel_ids" });
        this.livechat_channel_member_history_ids = fields.Many(
            "im_livechat.channel.member.history",
            { inverse: "channel_id" }
        );
        this.livechat_customer_history_ids = fields.Many("im_livechat.channel.member.history", {
            inverse: "channelAsCustomerHistory",
        });
        this.livechat_customer_partner_ids = fields.Many("res.partner");
        this.livechat_expertise_ids = fields.Many("im_livechat.expertise");
        this.livechat_lang_id = fields.One("res.lang");
        this.livechat_looking_for_help_since_dt = fields.Datetime();
        /** @type {"in_progress"|"need_help"|undefined} */
        this.livechat_status = undefined;
        this.livechat_end_dt = fields.Datetime();
        this.livechat_operator_id = fields.One("res.partner");
        /** @type {string|undefined} */
        this.livechat_outcome = undefined;
        this.livechat_note = fields.Html();
        /** @type {string|undefined} */
        this.livechatNoteText = undefined;
        this.onChange(
            () => [this.livechat_note],
            function onChangeLivechatNote(livechat_note) {
                if (livechat_note !== undefined) {
                    this.livechatNoteText = convertBrToLineBreak(livechat_note || "");
                }
            },
            { immediate: true }
        );
        this.livechatVisitorMember = this.computed(() => {
            if (this.channel_type !== "livechat") {
                return;
            }
            return [...this.channel_member_ids]
                .sort((a, b) => a.id - b.id)
                .find((member) => member.livechat_member_type === "visitor");
        });
        this.livechatWelcomeMessage = this.computed(() => this.computeLivechatWelcomeMessage());
        this.storeAsActiveVisitorLivechats = fields.One("Store", {
            /** @this {import("models").DiscussChannel} */
            compute() {
                return this.channel_type === "livechat" &&
                    !this.livechat_end_dt &&
                    (this.self_member_id?.eq(this.livechatVisitorMember) || this.isTransient)
                    ? this.store
                    : null;
            },
            inverse: "activeVisitorLivechats",
        });
        /** @type {import("@web/core/network/rpc").RPCError|import("@web/core/network/rpc").ConnectionLostError|import("@web/core/network/rpc").ConnectionAbortedError|undefined} */
        this.chatbotTriggerFailedError = undefined;
        /** @type {"1"|"3"|"5"|false|undefined} */
        this.livechat_rating = undefined;
        /**
         * Whether the chatbot is still the one answering the visitor: no human
         * operator joined yet and the session is ongoing. Only the live chat
         * widget runs the chatbot script.
         */
        this.isLivechatBotInCharge = this.computed(
            () =>
                this.channel_type === "livechat" &&
                Boolean(this.chatbot) &&
                !this.livechat_agent_history_ids.length &&
                !this.livechat_end_dt
        );
        /**
         * Whether the visitor should still be asked to rate this session: it
         * ended less than a day ago and has no rating yet (the first rating is
         * kept, from whichever tab it comes).
         */
        this.isLivechatFeedbackPending = this.computed(
            () =>
                this.channel_type === "livechat" &&
                this.self_member_id?.livechat_member_type === "visitor" &&
                Boolean(this.livechat_end_dt) &&
                !this.livechat_rating &&
                this.livechat_end_dt.plus({ days: 1 }) > DateTime.now()
        );
    },
    get allowDescriptionTypes() {
        return [...super.allowDescriptionTypes, "livechat"];
    },
    get allowEditDescription() {
        return (
            super.allowEditDescription ||
            (this.channel_type === "livechat" && this.store.has_access_livechat)
        );
    },
    get allowedToLeaveChannelTypes() {
        return [...super.allowedToLeaveChannelTypes, "livechat"];
    },
    /** @override */
    _computeCanHide() {
        if (this.channel_type === "livechat") {
            return (
                this.isLocallyPinned && !this.self_member_id && this.livechat_status !== "need_help"
            );
        }
        return super._computeCanHide(...arguments);
    },
    get computedDisplayName() {
        if (this.channel_type !== "livechat") {
            return super.computedDisplayName;
        }
        const selfMemberType = this.isTransient
            ? "visitor"
            : this.self_member_id?.livechat_member_type;
        let memberNames = this.correspondents
            .filter((m) => {
                if (selfMemberType === "visitor") {
                    return m.livechat_member_type === "agent";
                }
                return m.livechat_member_type === "visitor";
            })
            .map((m) => m.name);
        if (!memberNames.length) {
            let histories = this.livechat_customer_history_ids;
            if (selfMemberType === "visitor") {
                histories = this.livechat_agent_history_ids.length
                    ? this.livechat_agent_history_ids
                    : this.livechat_bot_history_ids;
            }
            memberNames = histories
                .map((h) => this.getPersonaName(h.partner_id || h.guest_id))
                .filter(Boolean);
        }
        return memberNames.length
            ? formatList(memberNames, { style: "standard-narrow" })
            : super.computedDisplayName;
    },
    /** @returns {import("models").Message|undefined} */
    computeLivechatWelcomeMessage() {},
    get isHideUntilNewMessageSupported() {
        if (this.livechat_end_dt) {
            return false;
        }
        return super.isHideUntilNewMessageSupported;
    },
    get livechatShouldAskLeaveConfirmation() {
        if (
            this.isTransient ||
            this.livechat_end_dt ||
            !this.self_member_id ||
            this.channel_type !== "livechat"
        ) {
            return false;
        }
        const hasOtherAgent = this.channel_member_ids.some(
            (m) => m.livechat_member_type === "agent" && m.notEq(this.self_member_id)
        );
        return this.self_member_id.livechat_member_type === "visitor" || !hasOtherAgent;
    },
    get typesAllowingCalls() {
        return [...super.typesAllowingCalls, "livechat"];
    },
    get membersThatCanSeen() {
        return super.membersThatCanSeen.filter((member) => member.livechat_member_type !== "bot");
    },
    get chatChannelTypes() {
        return [...super.chatChannelTypes, "livechat"];
    },
    get memberListTypes() {
        return [...super.memberListTypes, "livechat"];
    },
    get showCorrespondentCountry() {
        if (this.channel_type === "livechat") {
            return (
                this.correspondent?.livechat_member_type === "visitor" &&
                Boolean(this.correspondentCountry)
            );
        }
        return super.showCorrespondentCountry;
    },
    get showImStatus() {
        if (this.self_member_id?.livechat_member_type === "visitor") {
            return false;
        }
        return (this.channel_type === "livechat" && this.correspondent) || super.showImStatus;
    },
    get allow_invite_by_email() {
        return this.channel_type === "livechat" || super.allow_invite_by_email;
    },
    get composerHidden() {
        if (this.channel?.channel_type === "livechat") {
            return !!this.livechat_end_dt;
        }
        return super.composerHidden;
    },

    get composerHiddenText() {
        if (this.channel?.channel_type === "livechat" && this.livechat_end_dt) {
            return _t("This live chat conversation has ended.");
        }
        return super.composerHiddenText;
    },
    get transcriptUrl() {
        return url(`/im_livechat/download_transcript/${this.id}`);
    },
    /**
     * End the session as its visitor: the session is closed for everyone, the
     * visitor stays a member so that they can still read, rate and download it.
     */
    async endLivechatAsVisitor() {
        this.chatbot?.stop();
        if (this.store.rtc?.localChannel?.eq(this)) {
            await this.store.rtc.leaveCall(this);
        }
        await rpc("/im_livechat/visitor_leave_session", { channel_id: this.id });
    },
};
patch(DiscussChannel.prototype, discussChannelPatch);
