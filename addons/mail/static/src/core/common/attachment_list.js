import { AttachmentDeleteDialog } from "@mail/core/common/attachment_delete_dialog";
import { Gif } from "@mail/core/common/gif";
import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { useSearchHighlight } from "@mail/core/common/message_search_plugin";
import { propStatic, useMaybePlugin, usePropsPlus } from "@mail/utils/common/hooks";

import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { isMobileOS } from "@web/core/browser/feature_detection";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { downloadFile } from "@web/core/network/download";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_plugin";
import { formatDate, formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { sortBy } from "@web/core/utils/arrays";
import { useService } from "@web/core/utils/hooks";
import { url } from "@web/core/utils/urls";

import { attClassObjectToString } from "@mail/utils/common/format";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

class Actions extends Component {
    static components = { Dropdown, DropdownItem };
    static template = "mail.Actions";
    props = useProps({
        actions: t.array(
            t.object({
                label: t.string(),
                icon: t.string(),
                iconClass: t.string().optional(),
                sequence: t.number(),
                class: t.string().optional(),
                attrs: t.object().optional(),
                onSelect: t.function([t.instanceOf(Event)]),
            })
        ),
        showOnHover: t.boolean().optional(),
    });

    setup() {
        super.setup();
        this.actionsMenuState = useDropdownState();
    }

    sortedActions() {
        return sortBy(this.props.actions, "sequence");
    }
}

export class AttachmentList extends Component {
    static components = { Actions, Dropdown, DropdownItem, Gif };
    static template = "mail.AttachmentList";

    rootRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        Object.assign(this, { attClassObjectToString, formatDate, formatDateTime });
        this.store = useService("mail.store");
        this.messageHighlight = useMaybePlugin(MessageHighlightPlugin);
        this.maybeHighlight = useSearchHighlight();
        this.props = usePropsPlus({
            attachmentGroups: t.array(
                t.object({
                    attachment: t.instanceOf(this.store["ir.attachment"]),
                    duplicates: t.array(t.instanceOf(this.store["ir.attachment"])),
                })
            ),
            isSelecting: t.boolean().optional(false),
            onToggleSelected: t.function([t.instanceOf(this.store["ir.attachment"])]).optional(),
            selectedAttachments: t.array(t.instanceOf(this.store["ir.attachment"])).optional(),
            thread: propStatic(
                t.signal(t.instanceOf(this.store["mail.thread"])).optional(() => signal(null))
            ),
            unlinkAttachments: t.function(
                [t.array(t.instanceOf(this.store["ir.attachment"]))],
                t.or([t.promise(), t.literal(undefined)])
            ),
        });
        this.ui = usePlugin(UIPlugin);
        this.dialog = usePlugin(DialogPlugin);
        this.fileViewer = useFileViewer(this.rootRef);
        this.actionsMenuState = useDropdownState();
        this.isMobileOS = isMobileOS();
    }

    /**
     * @param {import("models").Attachment} attachment
     */
    isSelected(attachment) {
        return Boolean(this.props.selectedAttachments?.some((selected) => selected.eq(attachment)));
    }

    /**
     * @param {import("models").Attachment} attachment
     */
    getImageUrl(attachment) {
        if (attachment.uploading && attachment.tmpUrl) {
            return attachment.tmpUrl;
        }
        return url(attachment.urlRoute, {
            ...attachment.urlQueryParams,
        });
    }

    /**
     * @param {import("models").Attachment} attachment
     */
    canDownload(attachment) {
        return !attachment.uploading && !this.ancestors.inComposer;
    }

    /**
     * @param {import("models").Attachment} attachment
     */
    onClickDownload(attachment) {
        downloadFile(attachment.downloadUrl);
    }

    hasUnlinkConfirmation(attachment) {
        return true;
    }

    /**
     * @param {import("models").Attachment} attachment
     * @param {import("models").Attachment[]} [duplicates] every attachment the
     *  clicked one stands for, itself alone most of the time
     */
    onClickUnlink(attachment, duplicates = [attachment]) {
        if (this.ancestors.inComposer) {
            this.props.unlinkAttachments(duplicates);
            return true;
        }
        if (duplicates.every((duplicate) => !this.hasUnlinkConfirmation(duplicate))) {
            this.onConfirmUnlink(duplicates);
            return true;
        }
        if (duplicates.length > 1) {
            return new Promise((resolve) => {
                this.dialog.add(
                    AttachmentDeleteDialog,
                    {
                        groups: [{ attachment, duplicates }],
                        onDelete: (attachments) => {
                            this.onConfirmUnlink(attachments);
                            resolve(true);
                        },
                    },
                    { onClose: () => resolve(false) }
                );
            });
        }
        return new Promise((resolve) => {
            this.dialog.add(ConfirmationDialog, {
                title: _t("Delete Attachment"),
                body: _t(
                    'Are you sure you want to delete "%(name)s"?\nThis action cannot be undone.',
                    {
                        name: attachment.name,
                    }
                ),
                confirmLabel: _t("Delete Attachment"),
                cancel: () => resolve(false),
                confirm: () => {
                    this.onConfirmUnlink(duplicates);
                    resolve(true);
                },
            });
        });
    }

    /** @param {import("models").Attachment} attachment */
    canShowInConversation(attachment) {
        return (
            this.props.thread() &&
            attachment.message_ids.some((m) => m.thread?.eq(this.props.thread()))
        );
    }

    /** @param {import("models").Attachment} attachment */
    async onClickShowInConversation(attachment) {
        if (this.ui.isSmall() || this.ancestors.inChatWindow || this.ancestors.inMeetingView) {
            this.ancestors.inActionPanel?.close({ closeAll: true });
            this.ancestors.inMeetingView?.openChat();
        }
        // Give the time for menus to close before scrolling to the message.
        await new Promise((resolve) => setTimeout(() => requestAnimationFrame(resolve)));
        const message = attachment.message_ids.find((m) => m.thread?.eq(this.props.thread()));
        if (message) {
            await this.messageHighlight?.highlightMessage(message);
        }
    }

    /** @param {import("models").Attachment} attachment */
    onClickAttachment(attachment) {
        if (this.props.isSelecting) {
            this.props.onToggleSelected?.(attachment);
            return;
        }
        this.fileViewer.open(
            attachment,
            () => this.props.attachmentGroups.map((group) => group.attachment),
            {
                onUnlink: (file) => this.onClickUnlink(file),
                canUnlink: (file) => this.showDelete(file),
            }
        );
    }

    /**
     * @param {import("models").Attachment[]} attachments
     */
    async onConfirmUnlink(attachments) {
        await this.props.unlinkAttachments(attachments);
    }

    onImageLoaded() {
        this.ancestors.inThread?.onImageLoaded();
    }

    get isInChatWindowAndIsAlignedRight() {
        return this.ancestors.inChatWindow && this.ancestors.inMessage?.isAlignedRight;
    }

    /**
     * Compute the action items for the given attachment.
     *
     * @param {import("models").Attachment} attachment - The representative attachment for the actions.
     * @param {import("models").Attachment[]} [duplicates] - Array of duplicate attachments the action may operate on.
     * @returns {{label: TranslatedString, icon: string, iconClass?: string, sequence: number, class?: string, attrs?: Object, onSelect: function}[]} Array of action descriptors.
     */
    getActions(attachment, duplicates = [attachment]) {
        const res = [];
        if (!attachment.isImage && attachment.type === "url") {
            res.push({
                label: _t("Open Link"),
                icon: "open_in_new",
                sequence: 10,
                attrs: { href: attachment.url, target: "_blank" },
                onSelect: () => window.open(attachment.url, "_blank", "noopener"),
            });
        } else if (this.canDownload(attachment)) {
            res.push({
                label: _t("Download"),
                icon: "download",
                sequence: 10,
                onSelect: () => this.onClickDownload(attachment),
            });
        }
        if (this.canShowInConversation(attachment) && duplicates.length === 1) {
            res.push({
                label: this.showInConversationTooltip,
                icon: "chat_paste_go_2",
                sequence: 20,
                onSelect: () => this.onClickShowInConversation(attachment),
            });
        }
        if (this.showDelete(attachment)) {
            res.push({
                label: _t("Remove"),
                icon: "delete",
                iconClass: "oi-filled",
                sequence: 40,
                class: "text-danger",
                onSelect: () => this.onClickUnlink(attachment, duplicates),
            });
        }
        return res;
    }

    showDelete(attachment) {
        // in the composer they should all be implicitly deletable
        if (this.ancestors.inComposer) {
            return true;
        }
        if (!attachment.isDeletable) {
            return false;
        }
        // in messages users are expected to delete the message instead of just the attachment
        const message = this.ancestors.inMessage?.message;
        return !message || message.hasTextContent || this.props.attachmentGroups.length > 1;
    }

    get showInConversationTooltip() {
        return _t("Show in Conversation");
    }
}
