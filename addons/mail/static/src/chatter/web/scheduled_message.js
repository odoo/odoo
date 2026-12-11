import { AttachmentList } from "@mail/core/common/attachment_list";
import { useSearchHighlight } from "@mail/core/common/message_search_plugin";
import { RelativeTime } from "@mail/core/common/relative_time";
import { AvatarCard } from "@mail/core/web/avatar_card/avatar_card";
import { useMentionPreview } from "@mail/core/web/mention_preview";
import { groupAttachments } from "@mail/utils/common/attachments";
import { toggleFn } from "@mail/utils/common/signal";

import { Component, signal, types, usePlugin, useProps } from "@odoo/owl";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { useService } from "@web/core/utils/hooks";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

export const SCHEDULED_MESSAGE_TRUNCATE_THRESHOLD = 50; // arbitrary, ~ 1 line on large screen

export class ScheduledMessage extends Component {
    static template = "mail.ScheduledMessage";
    static components = {
        AttachmentList,
        RelativeTime,
    };

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({
            onScheduledMessageChanged: types.function([
                types.instanceOf(this.store["mail.thread"]),
            ]),
            scheduledMessage: types.instanceOf(this.store["mail.scheduled.message"]),
        });
        this.readMore = signal(false);
        this.toggleFn = toggleFn;
        this.avatarCard = usePopover(AvatarCard);
        this.mentionPreview = useMentionPreview();
        this.dialog = usePlugin(DialogPlugin);
        this.maybeHighlight = useSearchHighlight();
    }

    get isShort() {
        return (
            this.props.scheduledMessage.textContent.length < SCHEDULED_MESSAGE_TRUNCATE_THRESHOLD
        );
    }

    get scheduledDate() {
        return this.props.scheduledMessage.scheduled_date.toLocaleString(
            luxon.DateTime.DATETIME_SHORT
        );
    }

    get truncatedMessage() {
        return (
            this.props.scheduledMessage.textContent.substring(
                0,
                SCHEDULED_MESSAGE_TRUNCATE_THRESHOLD
            ) + "..."
        );
    }

    get attachmentGroups() {
        return groupAttachments(this.props.scheduledMessage.attachment_ids.map((a) => a));
    }

    async cancel() {
        const thread = this.props.scheduledMessage.thread;
        await this.props.scheduledMessage.cancel();
        this.props.onScheduledMessageChanged(thread);
    }

    onClick(ev) {
        if (this.mentionPreview.handleClick(ev)) {
            return;
        }
        this.props.scheduledMessage.store.handleClickOnLink(ev, this.props.scheduledMessage.thread);
    }

    /** @param {import("models").Attachment[]} attachments */
    async onClickAttachmentUnlink(attachments) {
        await this.store.removeAttachments(attachments);
    }

    onClickAuthor(ev) {
        if (!this.avatarCard.isOpen()) {
            this.avatarCard.open(ev.currentTarget, {
                id: this.props.scheduledMessage.author_id.id,
                model: "res.partner",
            });
        }
    }

    onClickCancel() {
        this.dialog.add(ConfirmationDialog, {
            body: _t("Are you sure you want to cancel the scheduled message?"),
            cancel: () => {},
            cancelLabel: _t("Close"),
            confirm: this.cancel.bind(this),
            confirmLabel: _t("Cancel Message"),
        });
    }

    async onClickEdit() {
        await this.props.scheduledMessage.edit();
        this.props.onScheduledMessageChanged(this.props.scheduledMessage.thread);
    }

    async onClickSendNow() {
        await this.props.scheduledMessage.send();
        this.props.onScheduledMessageChanged(this.props.scheduledMessage.thread);
    }
}
