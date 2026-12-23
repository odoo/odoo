import { Thread } from "@mail/core/common/thread";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

/** @type {Thread} */
const threadPatch = {
    /** @override */
    getScrollTarget() {
        if (this.channel?.self_member_id && this.props.thread.scrollUnread) {
            const separator = this.channel.self_member_id.new_message_separator;
            if (!this.props.thread.isLoadedAround(separator)) {
                // The first unread message was unloaded: wait for `fetchInitialMessages` to load it.
                return { key: separator };
            }
            const firstUnreadMessage = this.props.thread.firstUnreadMessage;
            return firstUnreadMessage ? { key: firstUnreadMessage.id } : { end: true };
        }
        return super.getScrollTarget(...arguments);
    },
    /** @override */
    onScrollTargetReached() {
        super.onScrollTargetReached(...arguments);
        const thread = this.props.thread;
        if (this.channel?.self_member_id && thread.scrollUnread) {
            thread.scrollUnread = false;
            if (this.shouldMarkAsReadOnScroll(thread)) {
                thread.markAsRead();
            }
        }
    },
    get newMessageBannerText() {
        if (this.channel?.self_member_id?.message_unread_counter > 1) {
            return _t("%s new messages", this.channel.self_member_id.message_unread_counter);
        }
        return _t("1 new message");
    },
    async onClickUnreadMessagesBanner() {
        await this.props.thread.loadAround({
            messageId: this.channel.self_member_id.new_message_separator_ui,
        });
        this.messageHighlight?.highlightMessage(this.props.thread.firstUnreadMessage);
    },
};
patch(Thread.prototype, threadPatch);
