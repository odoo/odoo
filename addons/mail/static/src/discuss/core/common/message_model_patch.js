import { Message } from "@mail/core/common/message_model";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").Message} */
const messagePatch = {
    setup() {
        super.setup();
        this.channel_id = this.computed(() => this.thread?.channel);
        this.hasEveryoneSeen = this.computed(() =>
            this.channel_id?.membersThatCanSeen.every((m) => m.hasSeen(this))
        );
        // computed for caching the value and not re-rendering all
        // messages when new_message_separator changes
        this.hasNewMessageSeparator = this.computed(
            () => this.channel_id?.self_member_id?.new_message_separator === this.id
        );
        this.hasSomeoneSeen = this.computed(() =>
            this.channel_id?.membersThatCanSeen
                .filter((member) => member.persona.notEq(this.author))
                .some((m) => m.hasSeen(this))
        );
        this.isMessagePreviousToLastSelfMessageSeenByEveryone = this.computed(() => {
            if (!this.channel_id?.lastSelfMessageSeenByEveryone) {
                return false;
            }
            return this.id < this.channel_id.lastSelfMessageSeenByEveryone.id;
        });
        this.linkedSubChannel = fields.One("discuss.channel", { inverse: "from_message_id" });
        this.threadAsFirstUnread = fields.One("mail.thread", { inverse: "firstUnreadMessage" });
        this.canForwardToConversations = this.computed(() =>
            Boolean(
                this.thread?.channel &&
                    !this.isEmpty &&
                    !this.poll &&
                    !["notification", "user_notification"].includes(this.message_type)
            )
        );
        /** original message, only set for those who can read it */
        this.forwarded_from_id = fields.One("mail.message");
        /** @type {boolean} */
        this.is_forwarded = false;
    },
    get editable() {
        // the content of a forwarded message is the one of its original message
        return !this.is_forwarded && super.editable;
    },
    /** @returns {import("models").ChannelMember[]} */
    get channelMemberHaveSeen() {
        return this.channel_id.membersThatCanSeen.filter(
            (m) => m.hasSeen(this) && m.persona.notEq(this.author)
        );
    },
    /**
     * @param {Thread} thread the thread being viewed
     * @returns {boolean}
     */
    showSeenIndicator(thread) {
        return (
            this.isSelfAuthored &&
            thread?.channel?.hasSeenFeature &&
            !this.isMessagePreviousToLastSelfMessageSeenByEveryone &&
            this.hasSomeoneSeen
        );
    },
};
patch(Message.prototype, messagePatch);
