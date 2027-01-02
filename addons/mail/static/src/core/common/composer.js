import { AttachmentList } from "@mail/core/common/attachment_list";
import { useAttachmentUploader } from "@mail/core/common/attachment_uploader_hook";
import { useCustomDropzone } from "@web/core/dropzone/dropzone_hook";
import { MailAttachmentDropzone } from "@mail/core/common/mail_attachment_dropzone";
import {
    MAIL_HTML_PLUGINS,
    MAIL_HTML_PLUGINS_SMALL_UI,
    MAIL_TEXT_PLUGINS,
} from "@mail/core/common/plugin/plugin_sets";
import { groupAttachments } from "@mail/utils/common/attachments";
import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { RecordLinkPlugin } from "@mail/core/common/record_link_plugin";
import {
    onExternalClick,
    propComputed,
    useMaybePlugin,
    usePropsPlus,
    useVisible,
} from "@mail/utils/common/hooks";
import {
    addLink,
    htmlToTextContentInline,
    parseAndTransform,
    trimEmptyBlocksAround,
} from "@mail/utils/common/format";
import { isDragSourceExternalFile } from "@mail/utils/common/misc";
import { Wysiwyg } from "@html_editor/wysiwyg";

import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { isEventHandled, markEventHandled } from "@web/core/utils/misc";
import { getViewportDimensions, useViewportChange } from "@web/core/utils/dvu";
import { useDebounced } from "@web/core/utils/timing";

import {
    Component,
    computed,
    EventBus,
    immediateEffect,
    markup,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillUnmount,
    proxy,
    shallowEqual,
    signal,
    t,
    untrack,
    useApp,
    useListener,
    useOnChange,
    usePlugin,
    useProps,
} from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import {
    htmlFormatList,
    htmlJoin,
    isHtmlEmpty,
    isMarkup,
    setElementContent,
} from "@web/core/utils/html";
import { FileUploader } from "@web/views/fields/file_handler";
import { isEmail } from "@web/core/utils/strings";
import {
    isDisplayStandalone,
    isIOS,
    isMobileOS,
    isMacOS,
} from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useComposerActions } from "@mail/core/common/composer_actions";
import { ActionList, CircleInlineAction } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { syntaxHighlightingEmbedding } from "@html_editor/others/embedded_components/backend/syntax_highlighting/syntax_highlighting";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { usePopover } from "@web/core/popover/popover_hook";
import { IndexedDB } from "@web/core/utils/indexed_db";
import { computedShallowEqual } from "@mail/utils/common/signal";
import { PANEL_CONTAINER_TYPE } from "@mail/core/common/action";

const EDIT_CLICK_TYPE = {
    CANCEL: "cancel",
    SAVE: "save",
};
/** Shorter than any soft keyboard, taller than other viewport changes. */
const SOFT_KEYBOARD_MIN_HEIGHT = 100;
/** Number of characters of the draft kept to preview it in the sidebar and in the chat bubbles. */
const DRAFT_PREVIEW_LENGTH = 200;
/** @type {Set<Composer>} in mount order, @see Composer.isFrontComposer */
const mountedComposers = new Set();
export const MENTION_AMOUNT_WARNING = 50;
export const COMPOSER_TYPES = {
    NOTE: "note",
    MESSAGE: "message",
};

/** Button to send the message, highlighted once there is something to send. */
class SendMessageInlineAction extends CircleInlineAction {
    get classObj() {
        return {
            ...super.classObj,
            "o-sendMessageActive shadow-sm": this.action.isActive,
        };
    }
}

class FullComposerRecoveryPopover extends Component {
    static template = "mail.FullComposerRecoveryPopover";

    setup() {
        super.setup(...arguments);
        this.store = useService("mail.store");
        this.props = useProps({
            close: t.function([]).optional(),
            composer: t.instanceOf(this.store["Composer"]),
            onClickFullRecover: t.function([]),
            onClickTextRecover: t.function([]),
        });
    }

    onClickFullRecover() {
        this.props.onClickFullRecover();
        this.props.close();
    }

    onClickTextRecover() {
        this.props.onClickTextRecover();
        this.props.close();
    }
}

export class Composer extends Component {
    static components = {
        ActionList,
        AttachmentList,
        Dropdown,
        DropdownItem,
        FileUploader,
        Wysiwyg,
    };
    static template = "mail.Composer";

    app = useApp();

    extraActionsRef = signal.ref(HTMLDivElement);
    fileUploaderRef = signal.ref(HTMLButtonElement);
    moreActionsRef = signal.ref(HTMLDivElement);
    quickActionsRef = signal.ref(HTMLDivElement);
    /**
     * The editor of the HTML composer once ready, i.e. attached to its editable.
     * @type {import("@odoo/owl").Signal<import("@html_editor/editor").Editor>}
     */
    readyEditor = signal(undefined);

    setup() {
        super.setup();
        this.ancestors = useAncestors({ inComposer: true });
        /** @type {import("@html_editor/editor").Editor} */
        this.editor = undefined;
        this.isMobileOS = isMobileOS();
        this.isIosPwa = isIOS() && isDisplayStandalone();
        /**
         * Whether the soft keyboard covers the bottom of the screen, where the iOS home bar is.
         * Unlike the focus, it changes only once the keyboard has moved, never under a tap.
         */
        this.isSoftKeyboardOpen = signal(false);
        if (this.isIosPwa) {
            // The tallest viewport at the current width is the one without the keyboard.
            let fullWidth = 0;
            let fullHeight = 0;
            const updateSoftKeyboardOpen = () => {
                const { width, height } = getViewportDimensions();
                if (width !== fullWidth) {
                    fullWidth = width;
                    fullHeight = 0;
                }
                fullHeight = Math.max(fullHeight, height);
                this.isSoftKeyboardOpen.set(height < fullHeight - SOFT_KEYBOARD_MIN_HEIGHT);
            };
            updateSoftKeyboardOpen();
            useViewportChange(updateSoftKeyboardOpen);
        }
        this.store = useService("mail.store");
        this.props = usePropsPlus({
            allowUpload: t.boolean().optional(true),
            autofocus: t.or([t.number(), t.boolean()]).optional(0),
            className: t.string().optional(""),
            composer: propComputed(t.instanceOf(this.store["Composer"])),
            disabled: t.boolean().optional(),
            dropzoneRef: t.signal(t.instanceOf(HTMLElement)).optional(),
            mode: t.selection(["compact", "normal", "extended"]).optional("normal"),
            onCloseFullComposerCallback: t.function([t.boolean()]).optional(),
            onDiscardCallback: t.function([t.instanceOf(Event)]).optional(),
            onPostCallback: t.function([]).optional(),
            placeholder: t.string().optional(),
            sidebar: t.boolean().optional(true),
            showFullComposer: t.boolean().optional(true),
            type: t.or([t.selection(["message", "note"]), t.literal(false)]).optional(),
        });
        this.rootRef = signal.ref(HTMLDivElement);
        this.composerActions = useComposerActions(this.composerActionsParams);
        this.EDIT_CLICK_TYPE = EDIT_CLICK_TYPE;
        this.OR_PRESS_SEND_KEYBIND = _t("or press %(send_keybind)s", {
            send_keybind: htmlJoin(
                this.sendKeybinds.map((key) => markup`<samp>${key}</samp>`),
                " + "
            ),
        });
        this.attachmentUploader = useAttachmentUploader(
            computed(() => this.thread),
            { composer: this.props.composer }
        );
        this.ui = usePlugin(UIPlugin);
        this.recordLink = usePlugin(RecordLinkPlugin);
        this.inputContainerRef = signal.ref(HTMLSpanElement);
        this.pickerContainerRef = signal.ref(HTMLDivElement);
        this.state = proxy({
            active: true,
            isFullComposerOpen: false,
        });
        // Block input while a message is being posted. The editable is not
        // turned off for this, because that would make it lose the focus.
        for (const type of ["beforeinput", "keydown", "paste", "cut", "drop"]) {
            useListener(
                this.inputContainerRef,
                type,
                (ev) => {
                    if (this.state.active || !this.editor?.editable.contains(ev.target)) {
                        return;
                    }
                    ev.stopPropagation();
                    if (type !== "keydown") {
                        // not on keydown, so that navigation keys still work
                        ev.preventDefault();
                    }
                },
                { capture: true }
            );
        }
        this.notification = usePlugin(NotificationPlugin);
        this.messageHighlight = useMaybePlugin(MessageHighlightPlugin);
        this.fullComposerRecoveryPopover = usePopover(FullComposerRecoveryPopover, {
            closeOnClickAway: false,
            closeOnEscape: false,
            position: "top-end",
            popoverClass:
                "dropdown-menu o-dropdown--menu bg-view overflow-visible o-rounded-bubble mx-1",
        });
        this.fullComposerBus = new EventBus();
        this.markEventHandled = markEventHandled;
        this.onDropFile = this.onDropFile.bind(this);
        this.saveContentDebounced = useDebounced(this.saveContent.bind(this), 5000, {
            execBeforeUnmount: true,
        });
        this.updateFromEditor = false;
        useListener(window, "beforeunload", this.saveContent.bind(this));
        useListener(
            window,
            "click",
            (ev) => {
                const target = ev.composedPath()[0];
                if (
                    this.ui.isSmall() &&
                    this.composerActions.panelAction &&
                    this.pickerContainerRef() &&
                    target !== this.pickerContainerRef() &&
                    !this.pickerContainerRef().contains(target)
                ) {
                    this.composerActions.panelAction.closePanel();
                }
            },
            { capture: true }
        );
        if (this.props.dropzoneRef) {
            if (this.props.composer().message) {
                useVisible(this.props.dropzoneRef, (isVisible) => {
                    this.props.composer().isEditComposerVisible = Boolean(isVisible);
                });
            }
            useCustomDropzone(
                this.props.dropzoneRef,
                MailAttachmentDropzone,
                {
                    extraClass: "o-mail-Composer-dropzone",
                    onDrop: this.onDropFile,
                },
                () =>
                    this.props.allowUpload &&
                    !this.isBehindMeeting() &&
                    (this.props.composer().message
                        ? this.props.composer().isEditComposerVisible
                        : !this.thread?.messageInEdition?.composer?.isEditComposerVisible)
            );
        }
        onExternalClick(this.rootRef, () => {
            // Clicking away cancels the selection, so that a later insertion
            // (e.g. an emoji) appends instead of replacing it. An open action
            // or "More" dropdown keeps it: its panel or menu is a popover,
            // rendered outside the composer. So does a click keeping the focus
            // in the editable, e.g. on a suggestion.
            const editable = this.editor?.editable;
            const hasFocus = editable?.contains(editable.getRootNode().activeElement);
            const hasOpenPanel =
                this.composerActions.panelAction ||
                this.composerActions.actions.some((action) => action.overlayState.isOpen);
            if (!hasFocus && !hasOpenPanel && !this.moreAction()?.isActive) {
                this.editor?.shared.mail_composer.cancelSelection();
            }
        });
        // on the patched composer (`focusRequest` is observed by the rendering): the text
        // changed with the request has to be rendered, and the composer may be moved around
        let focusedFor;
        const focusComposer = () => {
            const focus = this.focusRequest;
            const current = { focus, placeholder: this.props.placeholder };
            if (shallowEqual(current, focusedFor)) {
                return;
            }
            focusedFor = current;
            if (focus && this.isFrontComposer() && this.editor?.editable) {
                this.editor.shared.selection.focusEditable();
            }
        };
        onMounted(() => mountedComposers.add(this));
        onWillUnmount(() => mountedComposers.delete(this));
        onMounted(focusComposer);
        onPatched(focusComposer);
        useOnChange(
            () => [this.readyEditor(), this.placeholder],
            (readyEditor) => {
                // The placeholder is rendered by the editor as a hint: the
                // editor has no way to know it changed, so ask for a refresh.
                readyEditor?.shared.hint.updateHints();
            }
        );
        useOnChange(
            () => [this.readyEditor(), this.isEditorReadonly, this.isEditorDisabled],
            (readyEditor) => {
                readyEditor?.shared.mail_composer.updateEditableState();
            }
        );
        useOnChange(
            () => [this.props.composer().replyToMessage],
            (replyToMessage) => {
                if (replyToMessage) {
                    this.props.composer().autofocus++;
                }
            }
        );
        useOnChange(
            () => [this.props.composer().composerText],
            () => {
                const channel = this.props.composer().thread?.channel;
                if (channel) {
                    channel.draftPreview = htmlToTextContentInline(
                        this.props.composer().composerHtml
                    ).slice(0, DRAFT_PREVIEW_LENGTH);
                }
                this.saveContentDebounced();
            },
            { initialRun: false }
        );
        useOnChange(
            () => [this.readyEditor(), this.props.type],
            (readyEditor) => {
                if (readyEditor) {
                    this.syncMentionsWithComposerType();
                }
            }
        );
        // not before rendered: the actions are only complete once the setup (and its patches) ran
        useOnChange(
            () =>
                this.rootRef()
                    ? [
                          this.state.isFullComposerOpen,
                          this.props.composer().restoredFromFullComposer,
                          this.props.composer().message
                              ? this.moreAction()?.actionRef()
                              : this.composerActions.actions
                                    .find((action) => action.id === "open-full-composer")
                                    ?.actionRef(),
                      ]
                    : [],
            (isFullComposerOpen, restoredFromFullComposer, fullComposerButtonEl) => {
                if (isFullComposerOpen || !restoredFromFullComposer || !fullComposerButtonEl) {
                    this.fullComposerRecoveryPopover.close();
                    return;
                }
                if (this.fullComposerRecoveryPopover.isOpen()) {
                    return;
                }
                this.fullComposerRecoveryPopover.open(fullComposerButtonEl, {
                    composer: this.props.composer(),
                    onClickFullRecover: () => {
                        this.onClickFullComposer();
                        this.props.composer().restoredFromFullComposer = false;
                    },
                    onClickTextRecover: () => {
                        this.props.composer().restoredFromFullComposer = false;
                    },
                });
            }
        );
        onMounted(() => {
            if (!this.props.composer().composerText) {
                this.restoreContent();
            }
        });
        onWillUnmount(() => {
            this.props.composer().isFocused = false;
        });
        onWillDestroy(
            immediateEffect(() => {
                if (this.status === 2 /* DESTROYED */) {
                    return;
                }
                const composerHtml = this.props.composer().composerHtml;
                if (this.updateFromEditor) {
                    return;
                }
                if (!this.editor?.editable) {
                    return;
                }
                // only the content syncs the editor, not what the editor reads
                untrack(() => {
                    setElementContent(this.editor.editable, composerHtml);
                    this.editor.processThrough(
                        "html_compatibility_processors",
                        this.editor.editable
                    );
                    this.editor.shared.mail_composer.setCursorEnd();
                    this.editor.shared.history.commit();
                });
            })
        );
    }

    /**
     * Adds the mentioned records of the content.
     *
     * @param {Object} param0
     * @param {import("models").ResPartner[]} param0.partners
     * @param {import("models").ResRole[]} param0.roles
     */
    addMentions({ partners, roles }) {
        this.props.composer().mentionedPartners.add(...partners);
        this.props.composer().mentionedRoles.add(...roles);
        if (partners.length) {
            // also for a partner mentioned again, e.g. pasted in a note
            this.syncMentionsWithComposerType();
        }
    }

    /** @param {import("@mail/core/common/navigable_list").Option} option */
    addSuggestion(option) {
        if (option.cannedResponse) {
            this.props.composer().cannedResponses.push(option.cannedResponse);
        }
    }

    /**
     * Switches to the advanced composer for the current message only: the
     * saved choice of the user is kept.
     *
     * @returns {boolean} whether the advanced composer is active (already, or now)
     */
    enableAdvancedComposer() {
        if (!this.allowAdvancedComposer()) {
            return false;
        }
        if (!this.advancedComposerActive()) {
            this.props.composer().useAdvancedComposerOnce = true;
            this.props.composer().autofocus++;
        }
        return true;
    }

    /**
     * Keeps the mentions in sync with the current composer type.
     *
     * Mentions of partners that are not internal users must not be links in a
     * note: the note is internal, but the link would show up for portal users
     * of the record. The type can be switched (Send message <-> Log note) with
     * content already typed.
     */
    syncMentionsWithComposerType() {
        if (!this.ancestors.inChatter || !this.props.composer().mentionedPartners.length) {
            return;
        }
        this.editor.shared.mention.syncPartnerMentions((partnerId) => {
            const partner = this.props.composer().mentionedPartners.find((p) => p.id === partnerId);
            if (!partner) {
                return undefined;
            }
            const readonly = partner.partner_share && this.props.type === COMPOSER_TYPES.NOTE;
            return { partner, readonly };
        });
    }

    /** Whether the content can't be changed here, e.g. while it is in the full composer. */
    get isEditorReadonly() {
        return this.props.composer().restoredFromFullComposer;
    }

    /** Whether the content can't be edited at all. */
    get isEditorDisabled() {
        return this.props.disabled;
    }

    get areAllActionsDisabled() {
        return this.props.disabled;
    }

    /** Given to `useComposerActions`, @see ComposerActionComponentParams */
    get composerActionsParams() {
        return {
            addEmoji: (emoji) => this.addEmoji(emoji),
            allowAdvancedComposer: () => this.allowAdvancedComposer(),
            allowUpload: () => this.allowUpload,
            areAllActionsDisabled: () => this.areAllActionsDisabled,
            composer: this.props.composer,
            composerType: () => this.props.type,
            fileUploaderRef: this.fileUploaderRef,
            insertCannedResponse: (ev) => this.onClickInsertCannedResponse(ev),
            isExtended: () => this.extended,
            isFullComposerOpen: () => this.state.isFullComposerOpen,
            isSendButtonDisabled: () => this.isSendButtonDisabled,
            openFullComposer: () => this.onClickFullComposer(),
            postMessage: (body, postData) => this._sendMessage(body, postData),
            readyEditor: this.readyEditor,
            rootRef: this.rootRef,
            sendMessage: () => this.sendMessage(),
            showFullComposer: () => this.props.showFullComposer,
        };
    }

    quickActionsList = computed(() => this.composerActions.partition.quick);

    extraActionsList = computed(() => this.composerActions.partition.other);

    moreAction = computed(() => {
        if (this.props.mode === "extended" || this.composerActions.partition.other.length === 0) {
            return undefined;
        }
        return this.composerActions.more(this.composerActionsParams, {
            actions: [
                this.composerActions.partition.other,
                ...this.composerActions.partition.group,
            ],
            disabledCondition: ({ areAllActionsDisabled }) => areAllActionsDisabled(),
            icon: "add_circle",
            name: _t("More Actions"),
        });
    });

    moreActionsList = computedShallowEqual(() => [this.moreAction()]);

    get isMultiUpload() {
        return true;
    }

    get placeholder() {
        if (this.props.placeholder) {
            return this.props.placeholder;
        }
        if (this.thread?.channel) {
            if (this.thread.channel.channel_type === "channel") {
                const channelName = this.thread.channel.displayName;
                if (this.thread.channel.parent_channel_id) {
                    return _t('Message "%(subChannelName)s"', {
                        subChannelName: channelName,
                    });
                }
                return _t("Message #%(channelName)s…", { channelName });
            }
            return _t("Message %(thread name)s…", {
                "thread name": this.thread.channel.displayName,
            });
        }
        return "";
    }

    get wysiwygConfig() {
        return {
            content: untrack(() => this.props.composer().composerHtml),
            allowChecklist: false,
            baseContainers: ["DIV", "P"],
            Plugins: !this.advancedComposerActive()
                ? MAIL_TEXT_PLUGINS
                : this.ui.isSmall()
                ? MAIL_HTML_PLUGINS_SMALL_UI
                : MAIL_HTML_PLUGINS,
            composerPluginDependencies: {
                // Read lazily: the config is only read once, at editor
                // creation, but the placeholder can change afterwards.
                getPlaceholder: () => this.placeholder,
                getSavedSelection: () => {
                    const { composerHtml, editorSelection } = this.props.composer();
                    // only valid for the content it was saved with
                    return editorSelection?.composerHtml === composerHtml.toString()
                        ? editorSelection
                        : undefined;
                },
                getSuggestionPosition: () => (this.ancestors.inChatter ? "bottom-fit" : "top-fit"),
                getSuggestionTarget: () => this.inputContainerRef(),
                getThread: () => this.props.composer().targetThread,
                isEditable: () => !this.isEditorReadonly && !this.isEditorDisabled,
                isNote: () => this.props.type === COMPOSER_TYPES.NOTE,
                onBeforePaste: (selection, ev) => this.onPaste(ev),
                onFocusin: this.onFocusin.bind(this),
                onFocusout: this.onFocusout.bind(this),
                onInput: this.onInput.bind(this),
                enableAdvancedComposer: () => this.enableAdvancedComposer(),
                onInsertSuggestion: (option) => this.addSuggestion(option),
                onKeydown: this.onKeydown.bind(this),
                onMentions: (mentions) => this.addMentions(mentions),
                recordLink: this.recordLink,
                saveSelection: (selection) => {
                    this.props.composer().editorSelection = {
                        ...selection,
                        composerHtml: this.props.composer().composerHtml.toString(),
                    };
                },
            },
            embeddedComponentInfo: { app: this.app, env: this.env },
            resources: {
                embedded_components: [syntaxHighlightingEmbedding],
            },
            classList: [
                "o-mail-Composer-html",
                "min-w-0",
                ...(this.isMobileOS ? ["o-mobile"] : []),
            ],
            onChange: () => this.onChangeWysiwygContent(),
            onEditorReady: () => {
                if (!this.editor.shared.persistSelection.restore()) {
                    this.editor.shared.mail_composer.setCursorEnd();
                }
                this.editor.shared.history.commit();
                this.editor.shared.mail_composer.updateEditableState();
                this.readyEditor.set(this.editor);
            },
        };
    }

    onClickCancelOrSaveEditText(ev) {
        if (this.props.composer().message && ev.target.dataset?.type === EDIT_CLICK_TYPE.CANCEL) {
            this.props.onDiscardCallback(ev);
        }
        if (this.props.composer().message && ev.target.dataset?.type === EDIT_CLICK_TYPE.SAVE) {
            this.editMessage(ev);
        }
    }

    get compact() {
        return this.props.mode === "compact";
    }

    get normal() {
        return this.props.mode === "normal";
    }

    get extended() {
        return this.props.mode === "extended";
    }

    /** Incremented to (re)focus the composer. */
    get focusRequest() {
        return this.props.autofocus + this.props.composer().autofocus;
    }

    /** Whether the full screen meeting covers this composer. */
    isBehindMeeting() {
        return this.store.rtc.isFullscreen && !this.ancestors.inMeetingView;
    }

    /**
     * Whether this composer is the one to focus among those showing the same record.
     *
     * The same record can be shown several times, e.g. in the meeting chat and in Discuss behind
     * it. The last one mounted is in front, in each document (the meeting can be in a PiP window).
     */
    isFrontComposer() {
        const candidates = [...mountedComposers].filter(
            (composer) =>
                composer.props.composer().eq(this.props.composer()) &&
                composer.rootRef()?.ownerDocument === this.rootRef()?.ownerDocument &&
                !composer.isBehindMeeting()
        );
        return candidates.at(-1) === this;
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent({ action, inline }) {
        if (!inline) {
            return undefined;
        }
        return action.id === "send-message" ? SendMessageInlineAction : CircleInlineAction;
    }

    /**
     * "More Actions" opens above the composer. The pickers open in a popover on the actions,
     * except on a small screen where they open in the panel of the composer.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer({ action }) {
        if (action.definition.isMoreAction) {
            return { type: PANEL_CONTAINER_TYPE.DROPDOWN, position: "top-start" };
        }
        if (!this.ui.isSmall()) {
            return {
                type: PANEL_CONTAINER_TYPE.POPOVER,
                arrow: false,
                target: this.getPickerAnchor(action),
            };
        }
    }

    /**
     * @param {import("@mail/core/common/composer_actions").ComposerAction} action
     * @returns {HTMLElement|null} the actions bar of the composer showing the action
     */
    getPickerAnchor(action) {
        if (action.sequenceQuick) {
            return this.quickActionsRef();
        }
        return this.moreActionsRef() ?? this.extraActionsRef();
    }

    get CANCEL_OR_SAVE_EDIT_TEXT() {
        const substitutions = {
            open_samp: markup`<samp>`,
            close_samp: markup`</samp>`,
            open_em: markup`<em>`,
            close_em: markup`</em>`,
            open_cancel: markup`<button class="btn btn-link fst-italic p-0 align-baseline" data-type="${EDIT_CLICK_TYPE.CANCEL}">`,
            close_cancel: markup`</button>`,
            open_save: markup`<button class="btn btn-link fst-italic p-0 align-baseline" data-type="${EDIT_CLICK_TYPE.SAVE}">`,
            close_save: markup`</button>`,
            save_keyboard_shortcut: this.ancestors.inChatter
                ? isMacOS()
                    ? markup`CMD-Enter`
                    : markup`CTRL-Enter`
                : markup`Enter`,
        };
        return _t(
            "Press %(open_samp)sESC%(close_samp)s %(open_em)sto %(open_cancel)scancel%(close_cancel)s%(close_em)s, %(open_samp)s%(save_keyboard_shortcut)s%(close_samp)s %(open_em)sto %(open_save)ssave%(close_save)s%(close_em)s",
            substitutions
        );
    }

    get SEND_TEXT() {
        if (this.props.composer().message) {
            return _t("Save editing");
        }
        return this.props.type === "note" ? _t("Log") : _t("Send");
    }

    get sendKeybinds() {
        const modifierKey = isMacOS() ? _t("CMD") : _t("CTRL");
        return this.ancestors.inChatter ? [modifierKey, _t("Enter")] : [_t("Enter")];
    }

    get showComposerAvatar() {
        return !this.compact && this.props.sidebar;
    }

    get thread() {
        return this.props.composer().targetThread;
    }

    get allowUpload() {
        return this.props.allowUpload;
    }

    /** The stored choice is shared by everyone using the browser: only internal users get it. */
    allowAdvancedComposer() {
        return this.store.self_user?.share === false;
    }

    advancedComposerActive = computed(
        () => this.props.composer().useAdvancedComposer && this.allowAdvancedComposer()
    );

    get message() {
        return this.props.composer().message ?? null;
    }

    get extraData() {
        return this.thread.rpcParams;
    }

    get attachmentGroups() {
        return groupAttachments(this.props.composer().attachments);
    }

    get isSendButtonDisabled() {
        const attachments = this.props.composer().attachments;
        return (
            !this.state.active ||
            (this.props.composer().isComposerHtmlEmpty && attachments.length === 0) ||
            (!this.canPostWhileUploading && attachments.some(({ uploading }) => uploading))
        );
    }

    /**
     * Whether the message can be posted before its attachments are uploaded, as
     * a pending message waiting for them.
     */
    get canPostWhileUploading() {
        return Boolean(this.thread?.channel) && !this.props.composer().message;
    }

    /**
     * @param {import("models").Attachment[]} attachments
     */
    async unlinkAttachments(attachments) {
        const posted = this.message
            ? attachments.filter((attachment) => attachment.in(this.message.attachment_ids))
            : [];
        for (const attachment of posted) {
            this.props.composer().attachments.delete(attachment);
        }
        await this.attachmentUploader.unlink(
            attachments.filter((attachment) => !posted.includes(attachment))
        );
    }

    get hasSuggestions() {
        return Boolean(this.readyEditor()?.shared.suggestion.hasSuggestions());
    }

    onDropFile(ev) {
        if (isDragSourceExternalFile(ev.dataTransfer)) {
            for (const file of ev.dataTransfer.files) {
                this.attachmentUploader.uploadFile(file);
            }
        }
    }

    onCloseFullComposerCallback(isDiscard) {
        if (this.props.onCloseFullComposerCallback) {
            this.props.onCloseFullComposerCallback(isDiscard);
        } else {
            this.thread?.fetchNewMessages();
        }
    }

    onInput() {}

    /**
     * This doesn't work on firefox https://bugzilla.mozilla.org/show_bug.cgi?id=1699743
     */
    onPaste(ev) {
        if (!this.allowUpload) {
            return;
        }
        if (!ev.clipboardData?.items) {
            return;
        }
        if (ev.clipboardData.files.length === 0) {
            return;
        }
        ev.preventDefault();
        for (const file of ev.clipboardData.files) {
            this.attachmentUploader.uploadFile(file);
        }
    }

    onKeydown(ev) {
        switch (ev.key) {
            case "ArrowUp":
                if (
                    !this.ancestors.inChatter &&
                    this.props.composer().composerText === "" &&
                    this.props.composer().thread
                ) {
                    const messageToEdit = this.props.composer().thread.lastEditableMessageOfSelf;
                    if (messageToEdit) {
                        messageToEdit.enterEditMode();
                    }
                }
                break;
            case "Enter": {
                if (
                    isEventHandled(ev, "NavigableList.select") ||
                    document.querySelector(".o-we-SuggestionList .o-navigable") ||
                    !this.state.active
                ) {
                    ev.preventDefault();
                    return;
                }
                if (this.isMobileOS || ev.isComposing) {
                    return;
                }
                const modKey = isMacOS() ? ev.metaKey : ev.ctrlKey;
                const shouldPost = this.ancestors.inChatter ? modKey : !ev.shiftKey;
                if (!shouldPost) {
                    return;
                }
                ev.preventDefault(); // to prevent useless return
                if (this.props.composer().message) {
                    this.editMessage();
                } else {
                    this.sendMessage();
                }
                break;
            }
            case "Escape":
                if (isEventHandled(ev, "NavigableList.close")) {
                    return;
                }
                if (this.props.onDiscardCallback) {
                    this.props.onDiscardCallback();
                    markEventHandled(ev, "Composer.discard");
                }
                break;
        }
    }

    get fullComposerAdditionalContext() {
        // To be overridden by inheriting classes
        return {};
    }

    async onClickFullComposerGetAction() {
        const message = this.props.composer().message;
        this.props.composer().restoredFromFullComposer = false;
        const isEditing = Boolean(message);
        const allRecipients = isEditing
            ? message.partner_ids
            : [...this.thread.suggestedRecipients];
        if (!isEditing && this.props.type !== "note") {
            allRecipients.push(...this.thread.additionalRecipients);
            // auto-create partners:
            const newPartners = allRecipients.filter((recipient) => !recipient.partner_id);
            if (newPartners.length !== 0) {
                const recipientEmails = [];
                newPartners.forEach((recipient) => {
                    recipientEmails.push(recipient.email);
                });
                const partners = await rpc("/mail/partner/from_email", {
                    thread_model: this.thread.model,
                    thread_id: this.thread.id,
                    emails: recipientEmails,
                });
                for (const index in partners) {
                    const partnerData = partners[index];
                    const partner = this.store["res.partner"].insert(partnerData);
                    const email = recipientEmails[index];
                    const recipient = allRecipients.find((recipient) => recipient.email === email);
                    recipient.partner_id = partner.id;
                }
            }
        }
        const attachmentIds = isEditing
            ? message.attachment_ids.map((a) => a.id)
            : this.props.composer().attachments.map((attachment) => attachment.id);
        let default_body = this.props.composer().composerHtml;
        if (!isEditing) {
            if (isHtmlEmpty(default_body)) {
                // Reset signature when recovering an empty body.
                this.props.composer().emailAddSignature = true;
            }
            const signature = this.store.self_user?.getSignatureBlock();
            default_body = this.formatDefaultBodyForFullComposer(
                default_body,
                this.props.composer().emailAddSignature ? signature : ""
            );
        }
        const context = {
            default_attachment_ids: attachmentIds,
            default_body,
            default_email_add_signature: false,
            default_model: isEditing ? message.thread.model : this.thread.model,
            default_partner_ids: isEditing
                ? message.partner_ids.map((p) => p.id)
                : this.props.type === "note"
                ? []
                : allRecipients
                      .filter((r) => r.recipient_type !== "cc" && r.partner_id)
                      .map((r) => r.partner_id),
            default_partner_cc_ids: isEditing
                ? message.partner_cc_ids?.map((p) => p.id) || []
                : this.props.type === "note"
                ? []
                : allRecipients
                      .filter((r) => r.recipient_type === "cc" && r.partner_id)
                      .map((r) => r.partner_id),
            default_res_ids: isEditing ? [message.thread.id] : [this.thread.id],
            default_subtype_xmlid:
                this.props.type === "note" || (isEditing && message.isNote)
                    ? "mail.mt_note"
                    : "mail.mt_comment",
            body_contains_signature_only:
                !this.props.composer().composerText ||
                this.props.composer().composerText.trim().length === 0,
            default_message_id: isEditing ? message.id : undefined,
            // Changed in 18.2+: finally get rid of autofollow, following should be done manually
            sync_attachments_to_thread_composer: true,
            is_full_composer: true,
            ...this.fullComposerAdditionalContext,
        };
        const action = {
            name: isEditing
                ? message.isNote
                    ? _t("Editing note")
                    : _t("Editing message")
                : this.props.type === "note"
                ? _t("Log note")
                : _t("Compose Email"),
            type: "ir.actions.act_window",
            res_model: "mail.compose.message",
            view_mode: "form",
            views: [[false, "form"]],
            target: "new",
            context: context,
        };
        const options = {
            onClose: (args) => {
                // args === { dismiss: true } : click on 'X' or press escape
                // args === { special: true } : click on 'discard'
                const accidentalDiscard = args?.dismiss;
                const isDiscard = accidentalDiscard || args?.special;
                if (accidentalDiscard && !isEditing) {
                    this.fullComposerBus.trigger("ACCIDENTAL_DISCARD", {
                        onAccidentalDiscard: async (isEmpty) => {
                            if (!isEmpty) {
                                this.state.isFullComposerOpen = true;
                                this.saveContent();
                                await this.restoreContent();
                                this.state.isFullComposerOpen = false;
                            }
                        },
                    });
                } else {
                    this.clear();
                    if (isEditing) {
                        message.exitEditMode();
                    }
                }
                this.props.composer().replyToMessage = undefined;
                this.onCloseFullComposerCallback(isDiscard);
                this.state.isFullComposerOpen = false;
                // Use another event bus so that no message is sent to the
                // closed composer.
                this.fullComposerBus = new EventBus();
            },
            props: {
                fullComposerBus: this.fullComposerBus,
            },
        };
        return { action, options };
    }

    async onClickFullComposer(ev) {
        const { action, options } = await this.onClickFullComposerGetAction();
        await this.store.action.doAction(action, options);
        this.state.isFullComposerOpen = true;
    }

    /**
     * @param {string|ReturnType<markup>} defaultBody
     * @param {string|ReturnType<markup>} [signature=""]
     * @returns {ReturnType<markup>}
     */
    formatDefaultBodyForFullComposer(defaultBody, signature = "") {
        if (signature) {
            defaultBody = markup`${defaultBody}<br>${signature}`;
        }
        return markup`<div>${defaultBody}</div>`; // as to not wrap in <p> by html_sanitize
    }

    clear() {
        this.props.composer().clear();
        this.deleteSavedContent();
    }

    async processMessage(cb) {
        if (
            !this.canPostWhileUploading &&
            this.props.composer().attachments.some(({ uploading }) => uploading)
        ) {
            this.notification.add(_t("Please wait while the file is uploading."), {
                type: "warning",
            });
        } else if (this.canProcessMessage) {
            if (!this.state.active) {
                return;
            }
            this.state.active = false;
            await this.editor?.shared.mention.whenMentionsChecked();
            await this.editor?.shared.recordLink.whenRecordLinksRendered();
            // The type may have just been switched, before the layout effect.
            this.syncMentionsWithComposerType();
            let body = trimEmptyBlocksAround(this.props.composer().composerHtml);
            if (!this.advancedComposerActive()) {
                // Links are only styled while typing (VisualLinkPlugin): linkify them on post.
                body = parseAndTransform(body, addLink);
            }
            body = await this.recordLink.markRecordLinks(body);
            try {
                await cb(body);
            } finally {
                this.state.active = true;
            }
            if (this.props.onPostCallback) {
                this.props.onPostCallback();
            }
            this.clear();
        }
    }

    get canProcessMessage() {
        return (
            !this.props.composer().isComposerHtmlEmpty ||
            this.props.composer().attachments.length > 0 ||
            (this.message && this.message.attachment_ids.length > 0)
        );
    }

    async sendMessage() {
        this.composerActions.closePanels();
        if (this.props.composer().message) {
            this.editMessage();
            return;
        }
        // the mass mention confirmation needs the pasted mentions
        await this.editor?.shared.mention.whenMentionsChecked();
        if (this.props.type !== "note") {
            const allRecipients = [
                ...this.props.composer().thread.suggestedRecipients,
                ...this.props.composer().thread.additionalRecipients,
            ];
            const invalidRecipients = allRecipients.filter(
                (recipient) => !isEmail(recipient.email)
            );
            if (invalidRecipients.length) {
                const emails = invalidRecipients.map((recipient) => recipient.email).join(", ");
                this.notification.add(
                    invalidRecipients.length === 1
                        ? _t("%s is not a valid email address", emails)
                        : _t("%s are not valid email addresses", emails),
                    { type: "danger" }
                );
                return;
            }
        }
        const { specialMentions, roles } = this.store.getMentionsFromText(
            this.props.composer().composerHtml,
            {
                mentionedRoles: this.props.composer().mentionedRoles,
            }
        );
        const hasEveryoneBigMention =
            specialMentions.includes("everyone") &&
            this.props.composer().thread.channel?.member_count > MENTION_AMOUNT_WARNING;
        const rolesMentionAmount = roles.reduce((sum, role) => sum + (role.user_ids_count || 0), 0);
        if (hasEveryoneBigMention || rolesMentionAmount > MENTION_AMOUNT_WARNING) {
            const confirmDef = Promise.withResolvers();
            this.store.dialog.add(ConfirmationDialog, {
                body: _t(
                    "You're about to notify %(amount)s people with %(mention)s. Do you want to continue?",
                    {
                        amount: hasEveryoneBigMention
                            ? this.props.composer().thread.channel.member_count
                            : rolesMentionAmount,
                        mention: hasEveryoneBigMention
                            ? markup`<a class="o-discuss-mention pe-none">@everyone</a>`
                            : htmlFormatList(
                                  roles.map(
                                      (r) =>
                                          markup`<a class="o-discuss-mention pe-none">@${r.name}</a>`
                                  )
                              ),
                    }
                ),
                confirmLabel: _t("Send Message"),
                confirm: () => confirmDef.resolve(true),
                cancel: () => confirmDef.resolve(false),
            });
            if (!(await confirmDef.promise)) {
                return false;
            }
        }
        await this.processMessage(async (value) => {
            await this._sendMessage(value, this.postData, this.extraData);
        });
    }

    get postData() {
        return {
            attachments: [...(this.props.composer().attachments || [])],
            emailAddSignature: this.props.composer().emailAddSignature,
            isNote: this.props.type === "note",
            mentionedPartners: [...(this.props.composer().mentionedPartners || [])],
            mentionedRoles: [...(this.props.composer().mentionedRoles || [])],
            cannedResponseIds: this.props.composer().cannedResponses.map((c) => c.id),
            parentId: this.props.composer().replyToMessage?.id,
        };
    }

    /**
     * @typedef postData
     * @property {import("models").Attachment[]} attachments
     * @property {boolean} isNote
     * @property {number} parentId
     * @property {integer[]} mentionedPartnerIds
     * @property {Promise<import("models").Attachment|undefined>[]} [attachmentUploadPromises]
     */

    /**
     * @param {ReturnType<markup>} value message body
     * @param {postData} postData Message meta data info
     * @param {extraData} extraData Message extra meta data info needed by other modules
     */
    async _sendMessage(value, postData, extraData) {
        if (this.thread.channel && postData.attachments?.some(({ uploading }) => uploading)) {
            // Before `post` overrides await: a finished upload forgets its promise.
            postData.attachmentUploadPromises =
                this.attachmentUploader.attachmentUploadService.detachUploads(postData.attachments);
        }
        const post = this.thread.post.bind(this.thread, value, postData, extraData);
        this.deleteSavedContent();
        let message;
        if (this.thread.channel) {
            // feature of (optimistic) temp message
            post();
        } else {
            message = await post();
        }
        this.clearRawMentions();
        this.props.composer().cannedResponses = [];
        this.props.composer().replyToMessage = undefined;
        this.props.composer().emailAddSignature = true;
        this.props.composer().thread.additionalRecipients = [];
        return message;
    }

    async editMessage() {
        if (!this.askDeleteFromEdit) {
            await this.processMessage(async (value) =>
                this.props.composer().message.edit(value, this.props.composer().attachments, {
                    mentionedPartners: this.props.composer().mentionedPartners,
                    mentionedRoles: this.props.composer().mentionedRoles,
                })
            );
        } else {
            this.props.composer().message.showDeleteConfirm(this.rootRef, this.ancestors);
        }
        this.clearRawMentions();
    }

    clearRawMentions() {
        this.props.composer().mentionedPartners.length = 0;
        this.props.composer().mentionedRoles.length = 0;
    }

    get askDeleteFromEdit() {
        return (
            !this.props.composer().composerText && this.props.composer().attachments.length === 0
        );
    }

    onClickInsertCannedResponse(ev) {
        markEventHandled(ev, "composer.clickInsertCannedResponse");
        this.editor.shared.mail_composer.insert("::", { spaceBefore: true });
        if (!this.ui.isSmall() || !this.ancestors.inChatter) {
            this.props.composer().autofocus++;
        }
    }

    onChangeWysiwygContent() {
        this.updateFromEditor = true;
        // markup: editor content is trusted
        this.props.composer().composerHtml = markup(this.editor.getContent());
        if (!this.props.composer().isDirty) {
            this.props.composer().isDirty = true;
        }
        this.updateFromEditor = false;
    }

    onLoadWysiwyg(editor) {
        this.editor = editor;
        this.readyEditor.set(undefined);
    }

    addEmoji(str) {
        this.editor.shared.mail_composer.insert(str);
        if (this.ui.isSmall() && !this.ancestors.inChatter) {
            return false;
        } else {
            this.props.composer().autofocus++;
        }
    }

    onFocusin(ev) {
        ev.stopPropagation();
        this.props.composer().isFocused = true;
        if (this.props.composer().thread?.shouldMarkAsReadOnFocus) {
            this.props.composer().thread.markAsRead();
        }
    }

    onFocusout(ev) {
        if (
            [EDIT_CLICK_TYPE.CANCEL, EDIT_CLICK_TYPE.SAVE].includes(ev.relatedTarget?.dataset?.type)
        ) {
            // Edit or Save most likely clicked: early return as to not re-render (which prevents click)
            return;
        }
        this.props.composer().isFocused = false;
    }

    saveContent() {
        if (
            !this.state.active ||
            (this.props.composer().restoredFromFullComposer && !this.state.isFullComposerOpen)
        ) {
            return;
        }
        const saveContentToLocalStorage = async ({
            composerHtml,
            emailAddSignature,
            mentionedPartners,
            replyToMessageId,
            useAdvancedComposerOnce,
            fromFullComposer = this.props.composer().restoredFromFullComposer,
        }) => {
            if (isHtmlEmpty(composerHtml)) {
                await this.deleteSavedContent();
            } else {
                const db = new IndexedDB("mail");
                await db.write("composer", this.props.composer().localId, {
                    emailAddSignature,
                    mentionedPartners: mentionedPartners?.length ? mentionedPartners : undefined,
                    replyToMessageId,
                    useAdvancedComposerOnce: useAdvancedComposerOnce || undefined,
                    composerHtml: isMarkup(composerHtml) ? ["markup", composerHtml] : composerHtml,
                    fromFullComposer,
                });
            }
        };
        if (this.state.isFullComposerOpen) {
            this.fullComposerBus.trigger("SAVE_CONTENT", {
                onSaveContent: (...args) =>
                    saveContentToLocalStorage({ ...args[0], fromFullComposer: true }),
            });
        } else {
            saveContentToLocalStorage({
                composerHtml: this.props.composer().composerHtml,
                emailAddSignature: true,
                // name: matched on post, token: to mention a partner the user can't read
                mentionedPartners: this.props.composer().mentionedPartners.map((partner) => ({
                    id: partner.id,
                    mention_token: partner.mention_token,
                    name: partner.displayName,
                })),
                replyToMessageId: this.props.composer().replyToMessage?.id,
                useAdvancedComposerOnce: this.props.composer().useAdvancedComposerOnce,
                fromFullComposer: false,
            });
        }
    }

    async deleteSavedContent() {
        const channel = this.props.composer().thread?.channel;
        if (channel) {
            channel.draftPreview = "";
        }
        const db = new IndexedDB("mail");
        await db.delete("composer", this.props.composer().localId);
    }

    async restoreContent() {
        const db = new IndexedDB("mail");
        const config = await db.read("composer", this.props.composer().localId);
        if (!config) {
            await this.deleteSavedContent();
            return;
        }
        if (!isHtmlEmpty(config.composerHtml)) {
            if (this.props.composer().thread && !this.props.composer().thread.channel) {
                this.props.composer().restoredFromFullComposer = config.fromFullComposer;
            }
            this.props.composer().emailAddSignature = config.emailAddSignature;
            this.props.composer().useAdvancedComposerOnce = Boolean(config.useAdvancedComposerOnce);
            this.props.composer().composerHtml = config.composerHtml;
            if (config.mentionedPartners) {
                this.props.composer().mentionedPartners = config.mentionedPartners.map(
                    ({ id, mention_token, name }) => {
                        const partner = this.store["res.partner"].insert({ id });
                        // the values of the store are more up-to-date than the saved ones
                        partner.mention_token ??= mention_token;
                        partner.name ??= name;
                        return partner;
                    }
                );
            }
        }
        if (Number.isInteger(config.replyToMessageId)) {
            this.props.composer().replyToMessage = this.store["mail.message"].insert(
                config.replyToMessageId
            );
        }
    }
}

registry.category("lazy_components").add("mail.Composer", Composer);
