import { ScheduledMessage } from "@mail/chatter/web/scheduled_message";
import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { AttachmentDeleteDialog } from "@mail/core/common/attachment_delete_dialog";
import { AttachmentList } from "@mail/core/common/attachment_list";
import { useAttachmentUploader } from "@mail/core/common/attachment_uploader_hook";
import { usePopoutAttachment } from "@mail/core/common/attachment_view";
import { MailAttachmentDropzone } from "@mail/core/common/mail_attachment_dropzone";
import { MessageCardList } from "@mail/core/common/message_card_list";
import { MessageSearchPlugin } from "@mail/core/common/message_search_plugin";
import { SearchMessageInput } from "@mail/core/common/search_message_input";
import { SearchMessageResult } from "@mail/core/common/search_message_result";
import { Activity } from "@mail/core/web/activity";
import { FollowerList, useFollowerListNavigation } from "@mail/core/web/follower_list";
import { groupAttachments } from "@mail/utils/common/attachments";
import { mergeProps } from "@mail/utils/common/hooks";
import { assignGetter, isDragSourceExternalFile } from "@mail/utils/common/misc";

import {
    providePlugins,
    signal,
    t,
    untrack,
    useEffect,
    useOnChange,
    usePlugin,
    useProps,
    useScope,
} from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { useCustomDropzone } from "@web/core/dropzone/dropzone_hook";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError, rpc } from "@web/core/network/rpc";
import { KeepLast } from "@web/core/utils/concurrency";
import { patch } from "@web/core/utils/patch";
import { Record } from "@web/model/relational_model/record";
import { FileUploader } from "@web/views/fields/file_handler";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

const CHATTER_PANEL = Object.freeze({
    ATTACHMENT: "ATTACHMENT",
    NONE: "NONE",
    SEARCH: "SEARCH",
});

export const DELAY_FOR_SPINNER = 1000;

Object.assign(Chatter.components, {
    Activity,
    AttachmentList,
    Dropdown,
    FileUploader,
    FollowerList,
    MessageCardList,
    ScheduledMessage,
    SearchMessageInput,
    SearchMessageResult,
});

/**
 * @type {import("@mail/chatter/web_portal_project/chatter").Chatter }
 */
const chatterPatch = {
    setup() {
        super.setup(...arguments);
        this.scope = useScope();
        // bind once so the references stay stable across renders
        this.onActivityChanged = this.onActivityChanged.bind(this);
        this.reloadParentView = this.reloadParentView.bind(this);
        mergeProps(
            this.props,
            useProps({
                has_activities: t.boolean().optional(true),
                hasAttachmentPreview: t.boolean().optional(false),
                hasParentReloadOnActivityChanged: t.boolean().optional(false),
                hasParentReloadOnAttachmentsChanged: t.boolean().optional(false),
                hasParentReloadOnFollowersUpdate: t.boolean().optional(false),
                hasParentReloadOnMessagePosted: t.boolean().optional(false),
                isAttachmentBoxVisibleInitially: t.boolean().optional(false),
                isChatterAside: t.boolean().optional(false),
                record: t.instanceOf(Record).optional(),
                saveRecord: t.function([]).optional(),
            })
        );
        // When there's no highlight in the URL (e.g. the record was opened in a new
        // window from the messaging menu), fall back to the one carried by the action
        // context.
        this.highlightMessage ??= this.props.record?.context?.highlight_message_id;
        this.keepLastSuggestedRecipientsUpdate = new KeepLast();
        useEffect(() => {
            const record = this.props.record;
            // Track the record identity + all of its field changes.
            if (record?.data) {
                Object.keys(record.data).forEach((field) => record.data[field]);
            }
            untrack(() => this.updateRecipients(record));
        });
        this.attachmentPopout = usePopoutAttachment({ thread: this.thread });
        this.CHATTER_PANEL = CHATTER_PANEL;
        Object.assign(this.state, {
            activePanel: this.props.isAttachmentBoxVisibleInitially
                ? CHATTER_PANEL.ATTACHMENT
                : CHATTER_PANEL.NONE,
            composerType: false,
            isSelectingAttachments: false,
            /** @type {number[]} ids of the attachments standing for the selected groups */
            selectedAttachmentIds: [],
            showActivities: true,
            showAttachmentLoading: false,
            showPinnedMessages: false,
            showScheduledMessages: true,
        });
        this.pinnedMessagesToggleRef = signal.ref(HTMLButtonElement);
        useOnChange(
            () => [
                this.state.showPinnedMessages,
                this.state.thread?.pinnedMessagesState,
                this.state.thread?.pinnedMessagesCount,
            ],
            (showPinnedMessages, pinnedMessagesState, pinnedMessagesCount) => {
                if (!(pinnedMessagesCount > 0)) {
                    // The section hides without pinned messages: it shows again collapsed.
                    this.state.showPinnedMessages = false;
                } else if (showPinnedMessages && pinnedMessagesState === undefined) {
                    // The loaded list was dropped for a fresher count: fetch it again.
                    this.fetchPinnedMessages();
                }
            }
        );
        this.dialog = usePlugin(DialogPlugin);
        providePlugins([MessageSearchPlugin], { thread: this.thread });
        this.messageSearch = usePlugin(MessageSearchPlugin);
        this.attachmentUploader = useAttachmentUploader(this.thread);
        this.followerListDropdown = useDropdownState();
        this.followerListNavigation = useFollowerListNavigation(this.followerListDropdown);
        /** @type {number|null} */
        this.loadingAttachmentTimeout = null;
        /** @type {Map<string, Function>} */
        this.uploadHandlers = new Map();
        this.isMobileOS = isMobileOS();
        useCustomDropzone(
            this.rootRef,
            MailAttachmentDropzone,
            {
                extraClass: "o-mail-Chatter-dropzone",
                /** @param {Event} ev */
                onDrop: async (ev) => {
                    if (this.state.composerType) {
                        return;
                    }
                    if (isDragSourceExternalFile(ev.dataTransfer)) {
                        const files = [...ev.dataTransfer.files];
                        if (!this.state.thread.id) {
                            const saved = await this.props.saveRecord?.();
                            if (!saved) {
                                return;
                            }
                        }
                        Promise.all(
                            files.map((file) => this.attachmentUploader.uploadFile(file))
                        ).then(() => {
                            if (this.hasParentReloadOnAttachmentsChanged) {
                                this.reloadParentView();
                            }
                        });
                        this.closeSearch();
                        this.state.activePanel = CHATTER_PANEL.ATTACHMENT;
                    }
                },
            },
            () =>
                (!this.store.meetingViewOpened || this.ancestors.inMeetingView) &&
                (this.thread()?.isTransient || this.thread()?.canPostMessage) &&
                !this.thread()?.messageInEdition?.composer?.isEditComposerVisible
        );
        useOnChange(
            () => [this.thread(), this.thread()?.isLoadingAttachments],
            (thread) => {
                if (!thread) {
                    return;
                }
                window.clearTimeout(this.loadingAttachmentTimeout);
                if (thread.isLoadingAttachments) {
                    this.loadingAttachmentTimeout = window.setTimeout(
                        () => (this.state.showAttachmentLoading = true),
                        DELAY_FOR_SPINNER
                    );
                } else {
                    this.state.showAttachmentLoading = false;
                    if (
                        this.state.activePanel !== CHATTER_PANEL.ATTACHMENT &&
                        this.props.isAttachmentBoxVisibleInitially &&
                        this.attachments.length > 0
                    ) {
                        this.closeSearch();
                        this.state.activePanel = CHATTER_PANEL.ATTACHMENT;
                    }
                }
                return () => window.clearTimeout(this.loadingAttachmentTimeout);
            }
        );
        useOnChange(
            () => [this.thread()?.status, this.attachments.length],
            (status, attachmentsLength) => {
                if (
                    !["new", "loading"].includes(status) &&
                    attachmentsLength === 0 &&
                    this.state.activePanel === CHATTER_PANEL.ATTACHMENT
                ) {
                    this.state.activePanel = CHATTER_PANEL.NONE;
                }
            }
        );
    },

    async updateRecipients(record, mode = this.state.composerType) {
        if (!record) {
            return;
        }
        const partnerIds = []; // Ensure that we don't have duplicates
        let email;
        (this.state.thread?.partner_fields ?? []).forEach((field) => {
            const value = record._changes[field];
            if (record.data[field] !== undefined && value) {
                partnerIds.push(value.id);
            }
        });
        const field = this.state.thread?.primary_email_field;
        if (field) {
            const value = record._changes[field];
            if (record.data[field] !== undefined && value) {
                email = value;
            }
        }
        if ((!partnerIds.length && !email) || mode !== "message" || this.scope.isDestroyed()) {
            return;
        }
        const thread = this.thread();
        const recipients = await this.keepLastSuggestedRecipientsUpdate.add(
            rpc("/mail/thread/recipients/get_suggested_recipients", {
                thread_model: thread.model,
                thread_id: thread.id,
                partner_ids: partnerIds,
                main_email: email,
            })
        );
        thread.suggestedRecipients = recipients.map((result) => ({
            display_name: result.display_name,
            email: result.email,
            partner_id: result.partner_id,
            name: result.name || result.email,
            recipient_type: result.recipient_type,
        }));
        thread.additionalRecipients = thread.additionalRecipients.filter((additionalRecipient) =>
            thread.suggestedRecipients.every(
                (suggestedRecipient) =>
                    suggestedRecipient.partner_id !== additionalRecipient.partner_id
            )
        );
    },

    /**
     * @returns {import("models").Activity[]}
     */
    get activities() {
        return this.state.thread?.sortedActivities ?? [];
    },

    get afterPostRequestList() {
        return [
            ...super.afterPostRequestList,
            "followers",
            "scheduledMessages",
            "suggestedRecipients",
            "suggestedSubject",
        ];
    },

    /**
     * Copies of a same file are grouped in the attachment box, where an image
     * repeated on every message would otherwise bury the relevant files.
     */
    get attachmentGroups() {
        return groupAttachments(this.attachments, { byContent: true });
    },

    get attachments() {
        return this.state.thread?.sortedAttachments ?? [];
    },

    /** Shows the amount of selected files, to confirm the selection at a glance. */
    get deleteSelectedAttachmentsLabel() {
        const count = this.state.selectedAttachmentIds.length;
        if (count === 1) {
            return _t("Delete 1 file");
        }
        return _t("Delete %(count)s files", { count });
    },

    get chatterAncestor() {
        const res = super.chatterAncestor;
        assignGetter(res, { aside: () => this.props.isChatterAside });
        Object.assign(res, { toggleComposer: this.toggleComposer.bind(this) });
        return res;
    },

    get followerButtonLabel() {
        return _t("Show Followers");
    },

    /**
     * @returns {boolean}
     */
    get isDisabled() {
        return !this.state.thread.id || !this.state.thread?.hasReadAccess;
    },

    get requestList() {
        return [
            ...super.requestList,
            "activities",
            "attachments",
            "contact_fields",
            "defaultSubject",
            "followers",
            "pinned_message_count",
            "scheduledMessages",
            "showSubjectInSmallComposer",
            "suggestedRecipients",
            "suggestedSubject",
        ];
    },

    get scheduledMessages() {
        return this.state.thread?.sortedScheduledMessages ?? [];
    },

    get selectedAttachmentGroups() {
        return this.attachmentGroups.filter((group) =>
            this.state.selectedAttachmentIds.includes(group.attachment.id)
        );
    },

    get selectedAttachments() {
        return this.selectedAttachmentGroups.map((group) => group.attachment);
    },

    changeThread(threadModel, threadId) {
        super.changeThread(...arguments);
        this.state.showPinnedMessages = false;
        this.discardAttachmentSelection();
        if (threadId === false) {
            this.state.composerType = false;
        } else {
            this.onThreadCreated?.(this.state.thread);
            this.onThreadCreated = null;
            this.closeSearch();
        }
    },

    closeSearch() {
        if (this.state.activePanel !== CHATTER_PANEL.SEARCH) {
            return;
        }
        this.messageSearch.reset();
        this.state.activePanel = CHATTER_PANEL.NONE;
    },

    discardAttachmentSelection() {
        this.state.isSelectingAttachments = false;
        this.state.selectedAttachmentIds = [];
    },

    /** @override */
    async load(thread, requestList) {
        await super.load(...arguments);
        if (!thread?.id || !this.state.thread?.eq(thread)) {
            return;
        }
        const dataRequestList = requestList.filter((r) => r !== "messages");
        if (requestList.includes("messages") && !dataRequestList.includes("pinned_message_count")) {
            // The messages fetched may have been pinned by other users, of which there is no
            // notification: their count tells whether to show the section.
            dataRequestList.push("pinned_message_count");
        }
        const fetchesPinnedCount = dataRequestList.includes("pinned_message_count");
        const refetchPinnedMessages = fetchesPinnedCount && this.state.showPinnedMessages;
        if (refetchPinnedMessages) {
            // Requested in the same tick as the other data: both are fetched in one request.
            this.fetchPinnedMessages();
        }
        await thread.fetchThreadData(dataRequestList);
        if (
            fetchesPinnedCount &&
            !refetchPinnedMessages &&
            thread.pinnedMessagesState === "loaded"
        ) {
            // The count just fetched is fresher than the list loaded earlier, which misses the
            // messages (un)pinned by other users.
            thread.pinnedMessagesState = undefined;
        }
        this.updateRecipients(this.props.record);
    },

    onActivityChanged(thread) {
        this.load(thread, this.initialRequestList);
        if (this.props.hasParentReloadOnActivityChanged) {
            this.reloadParentView();
        }
    },

    onAddFollowers() {
        this.load(this.state.thread, ["followers", "suggestedRecipients"]);
        if (this.props.hasParentReloadOnFollowersUpdate) {
            this.reloadParentView();
        }
    },

    onClickAddAttachments() {
        this.closeSearch();
        if (this.attachments.length === 0) {
            return;
        }
        const isOpening = this.state.activePanel !== CHATTER_PANEL.ATTACHMENT;
        this.state.activePanel = isOpening ? CHATTER_PANEL.ATTACHMENT : CHATTER_PANEL.NONE;
        this.discardAttachmentSelection();
        if (isOpening) {
            this.rootRef().scrollTop = 0;
            this.state.thread.scrollTop = "bottom";
        }
    },

    async onClickAttachFile(ev) {
        if (this.state.thread.id) {
            return;
        }
        const saved = await this.props.saveRecord?.();
        if (!saved) {
            return false;
        }
    },
    /**
     * Copies usually affect more than a single file, so deleting them one by
     * one is fastidious: this deletes them for every selected group at once.
     */
    onClickDeleteSelectedAttachments() {
        this.dialog.add(AttachmentDeleteDialog, {
            groups: this.selectedAttachmentGroups,
            onDelete: async (attachments) => {
                this.discardAttachmentSelection();
                await this.unlinkAttachments(attachments);
            },
        });
    },
    onClickSearch() {
        if (this.state.activePanel === CHATTER_PANEL.SEARCH) {
            this.closeSearch();
        } else {
            this.state.activePanel = CHATTER_PANEL.SEARCH;
        }
        this.state.composerType = false;
    },
    onClickSelectAttachments() {
        this.state.isSelectingAttachments = true;
        this.state.selectedAttachmentIds = [];
    },

    onCloseFullComposerCallback(isDiscard) {
        this.toggleComposer();
        this.load(this.thread(), this.thread().fullComposerCloseRequestList);
        if (!isDiscard) {
            this.reloadParentView();
        }
    },

    /** @param {import("models").Thread} thread */
    onFollowerChanged(thread) {
        if (thread?.eq(this.state.thread)) {
            this.reloadParentView();
        }
    },

    onPostCallback() {
        if (this.hasParentReloadOnMessagePosted) {
            this.reloadParentView();
        }
        this.toggleComposer();
        super.onPostCallback();
    },

    /** @param {import("models").Thread} thread */
    onScheduledMessageChanged(thread) {
        // reload messages as well as a scheduled message could have been sent
        this.load(thread, ["scheduledMessages", "messages"]);
        // sending a message could trigger another action (eg. move so to quotation sent)
        this.reloadParentView();
    },

    /** @param {import("models").Thread} thread */
    onUploaded({ thread } = {}) {
        const threadLocalId = thread.localId;
        if (!this.uploadHandlers.has(threadLocalId)) {
            const self = this;
            this.uploadHandlers.set(threadLocalId, async function handleUpload(data) {
                try {
                    await self.attachmentUploader.uploadData(data, { thread });
                    if (!thread.eq(self.state.thread)) {
                        return;
                    }
                    if (self.hasParentReloadOnAttachmentsChanged) {
                        self.reloadParentView();
                    }
                    self.closeSearch();
                    self.state.activePanel = CHATTER_PANEL.ATTACHMENT;
                    if (self.rootRef()) {
                        self.rootRef().scrollTop = 0;
                    }
                    self.state.thread.scrollTop = "bottom";
                } finally {
                    self.uploadHandlers.delete(threadLocalId);
                }
            });
        }
        return this.uploadHandlers.get(threadLocalId);
    },

    async reloadParentView() {
        if (this.scope.isDestroyed()) {
            return;
        }
        if (this.props.saveRecord && !(await this.props.saveRecord())) {
            return;
        }
        if (this.props.record) {
            await this.props.record.load();
        }
    },

    async scheduleActivity() {
        this.closeSearch();
        const schedule = async (thread) => {
            await this.store.scheduleActivity(thread.model, [thread.id]);
            this.load(thread, ["activities", "messages"]);
            if (this.props.hasParentReloadOnActivityChanged) {
                await this.reloadParentView();
            }
        };
        if (this.state.thread.id) {
            schedule(this.state.thread);
        } else {
            this.onThreadCreated = schedule;
            this.props.saveRecord?.();
        }
    },

    toggleActivities() {
        this.state.showActivities = !this.state.showActivities;
    },

    /** @param {import("models").Attachment} attachment */
    toggleAttachmentSelected(attachment) {
        const { selectedAttachmentIds } = this.state;
        this.state.selectedAttachmentIds = selectedAttachmentIds.includes(attachment.id)
            ? selectedAttachmentIds.filter((id) => id !== attachment.id)
            : [...selectedAttachmentIds, attachment.id];
    },

    toggleComposer(mode = false, { force = false } = {}) {
        this.closeSearch();
        const toggle = async () => {
            if (!force && this.state.composerType === mode) {
                this.state.composerType = false;
            } else {
                if (mode === "message") {
                    await this.updateRecipients(this.props.record, mode);
                }
                this.state.composerType = mode;
            }
        };
        if (this.state.thread.id) {
            toggle();
        } else {
            this.onThreadCreated = toggle;
            this.props.saveRecord?.();
        }
    },

    fetchPinnedMessages() {
        this.state.thread?.fetchPinnedMessages().catch((error) => {
            // A failed request shows the error with a retry: let any other error through.
            if (!(error instanceof RPCError || error instanceof ConnectionLostError)) {
                throw error;
            }
        });
    },

    retryPinnedMessages() {
        // The Retry button goes away with the error: keep the focus on the section.
        this.pinnedMessagesToggleRef()?.focus();
        this.fetchPinnedMessages();
    },

    togglePinnedMessages() {
        this.state.showPinnedMessages = !this.state.showPinnedMessages;
        if (this.state.showPinnedMessages) {
            this.fetchPinnedMessages();
        }
    },

    toggleScheduledMessages() {
        this.state.showScheduledMessages = !this.state.showScheduledMessages;
    },

    /** Trimming the attachment list of the record keeps the posted files on their message. */
    async unlinkAttachments(attachments) {
        await this.attachmentUploader.unlink(attachments, { keepOnMessages: true });
        if (this.hasParentReloadOnAttachmentsChanged) {
            this.reloadParentView();
        }
    },

    get showsAttachmentPopout() {
        return (
            !this.isMobileOS &&
            this.props.hasAttachmentPreview &&
            Boolean(this.state.thread.attachmentsInWebClientView.length)
        );
    },

    popoutAttachment() {
        this.attachmentPopout.popout();
    },

    get hasParentReloadOnMessagePosted() {
        return this.props.hasParentReloadOnMessagePosted;
    },

    get hasParentReloadOnAttachmentsChanged() {
        return this.props.hasParentReloadOnAttachmentsChanged;
    },
};
patch(Chatter.prototype, chatterPatch);
