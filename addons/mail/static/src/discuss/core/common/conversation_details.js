import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";

import { Component, computed, onMounted, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { url } from "@web/core/utils/urls";

const NOTIFICATION_LABELS = {
    all: _t("All messages"),
    mentions: _t("Mentions only"),
    no_notif: _t("Nothing"),
};

/**
 * The details of a conversation: who and what it is, then one row per section (members, pinned
 * messages, attachments, settings…) with a glimpse of its content. A row opens its section,
 * whose back button returns here. Modules add a glimpse to their row by extending the template
 * `mail.ConversationDetails.glimpse`.
 */
export class ConversationDetails extends Component {
    /** @see isGroupedSubPanel: the panel listing the sections, not one of them. */
    static isDetailsHub = true;
    static components = { ActionPanel, DiscussAvatar };
    static template = "mail.ConversationDetails";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.props = useProps({
            channel: t.instanceOf(useService("mail.store")["discuss.channel"]),
            close: t.function([]),
            /** The panels of the owner shown as sections, in their order. */
            sections: t.function([]),
        });
        this.infoAction = computed(() =>
            this.props.sections().find((action) => action.id === "channel-information")
        );
        /** The sections as rows, grouped like the actions: the conversation, then its settings. */
        this.rowGroups = computed(() => {
            const groups = new Map();
            for (const action of this.props.sections()) {
                if (action === this.infoAction()) {
                    continue;
                }
                if (!groups.has(action.sequenceGroup)) {
                    groups.set(action.sequenceGroup, []);
                }
                groups.get(action.sequenceGroup).push(action);
            }
            return [...groups.values()];
        });
        this.description = computed(() => (this.props.channel.description || "").trim());
        this.memberPreview = computed(() =>
            this.props.channel.channel_member_ids.filter((member) => member.avatarUrl).slice(0, 3)
        );
        this.notificationLabel = computed(() => {
            const channel = this.props.channel;
            if (channel.self_member_id?.mute_until_dt) {
                return _t("Muted");
            }
            return NOTIFICATION_LABELS[channel.channelNotifications];
        });
        onMounted(() => {
            if (this.props.sections().some((action) => action.id === "pinned-messages")) {
                this.props.channel.fetchPinnedMessages().catch(() => {});
            }
        });
    }

    get pinnedCount() {
        const channel = this.props.channel;
        return channel.pinnedMessagesState === "loaded"
            ? channel.thread.pinnedMessages.length
            : undefined;
    }

    get attachmentPreview() {
        return this.props.channel.thread.attachmentsInWebClientView
            .filter((attachment) => attachment.isImage)
            .slice(0, 3);
    }

    /** @param {import("models").Attachment} attachment */
    thumbnailUrl(attachment) {
        return url(attachment.urlRoute, { ...attachment.urlQueryParams });
    }

    /** @param {import("@mail/core/common/action").Action} action */
    open(action) {
        action.openPanel({ keepPrevious: true });
    }

    /** Arrow keys move between the rows, as in a menu. @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (!["ArrowDown", "ArrowUp"].includes(ev.key)) {
            return;
        }
        const rows = [...ev.currentTarget.querySelectorAll("[data-details-row]:not(:disabled)")];
        const index = rows.indexOf(document.activeElement);
        const next = rows[index + (ev.key === "ArrowDown" ? 1 : -1)];
        if (next) {
            ev.preventDefault();
            next.focus();
        }
    }
}
