import { useRootComponents } from "@html_editor/others/embedded_component_utils";
import { readonlySyntaxHighlightingEmbedding } from "@html_editor/others/embedded_components/core/syntax_highlighting/readonly_syntax_highlighting";

import { AttachmentList } from "@mail/core/common/attachment_list";
import { ImStatus } from "@mail/core/common/im_status";
import { LazyComposer } from "@mail/core/common/lazy_composer";
import { MessageInReply, onParentMessageClickType } from "@mail/core/common/message_in_reply";
import { MessageLinkPreviewList } from "@mail/core/common/message_link_preview_list";
import { MessageNotificationPopover } from "@mail/core/common/message_notification_popover";
import { MessageReactionMenu } from "@mail/core/common/message_reaction_menu";
import { MessageReactions } from "@mail/core/common/message_reactions";
import {
    renderPartnerMentionState,
    unrenderPartnerMentions,
} from "@mail/core/common/partner_mention";
import { Poll } from "@mail/core/common/poll";
import { PollResult } from "@mail/core/common/poll_result";
import { RECORD_LINK_SELECTOR, RecordLinkPlugin } from "@mail/core/common/record_link_plugin";
import { RelativeTime } from "@mail/core/common/relative_time";
import { groupAttachments } from "@mail/utils/common/attachments";

import {
    Component,
    computed,
    onMounted,
    onPatched,
    onWillUnmount,
    proxy,
    shallowEqual,
    signal,
    t,
    untrack,
    useOnChange,
    usePlugin,
    useScope,
} from "@odoo/owl";
import { MessageSearchPlugin, useSearchHighlight } from "@mail/core/common/message_search_plugin";

import { isMobileOS } from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { createElementWithContent } from "@web/core/utils/html";
import { nbsp } from "@web/core/utils/strings";
import { useMessageActions } from "./message_actions";
import { discussComponentRegistry } from "./discuss_component_registry";
import { NotificationMessage } from "./notification_message";
import {
    propComputed,
    propStatic,
    useForwardRefsToParent,
    useLongPress,
    useMaybePlugin,
    usePropsPlus,
    useRightClickMenu,
    useSwipe,
} from "@mail/utils/common/hooks";
import { ActionList, CircleInlineAction } from "@mail/core/common/action_list";
import { assignGetter, loadCssFromBundle } from "@mail/utils/common/misc";
import { MessageContextMenu } from "@mail/core/common/message_context_menu";
import { Priority } from "@mail/core/common/priority";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { isEventHandled, markEventHandled } from "@web/core/utils/misc";
import { renderToElement } from "@web/core/utils/render";
import { computedShallowEqual } from "@mail/utils/common/signal";
import { PANEL_CONTAINER_TYPE } from "@mail/core/common/action";
import { QuickReactionAction } from "@mail/core/common/quick_reaction_menu";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

/** Button of the dropdown of the actions that do not fit in the quick actions of a message. */
class MoreMessageInlineAction extends CircleInlineAction {
    get classObj() {
        return { ...super.classObj, "o-mail-Message-moreAction": true };
    }
}

export class Message extends Component {
    // This is the darken version of #71639e
    static SHADOW_LINK_COLOR = "#66598f";
    static SHADOW_HIGHLIGHT_COLOR = "#e99d00bf";
    static SHADOW_LINK_HOVER_COLOR = "#564b79";
    static components = {
        ActionList,
        AttachmentList,
        Composer: LazyComposer,
        Dropdown,
        ImStatus,
        MessageContextMenu,
        MessageInReply,
        MessageLinkPreviewList,
        MessageReactions,
        Popover: MessageNotificationPopover,
        Poll,
        PollResult,
        RelativeTime,
        NotificationMessage,
        Priority,
    };
    static template = "mail.Message";

    rootComponents = useRootComponents();
    scope = useScope();

    setup() {
        super.setup();
        this.ancestors = useAncestors({
            inMessage: assignGetter(
                {},
                {
                    isAlignedRight: () => this.isAlignedRight,
                    message: () => this.props.message,
                }
            ),
        });
        this.nbsp = nbsp;
        this.store = useService("mail.store");
        this.props = usePropsPlus({
            className: t.string().optional(),
            hasActions: t.boolean().optional(true),
            isFirstMessage: t.boolean().optional(),
            isReadOnly: propComputed(t.boolean().optional()),
            message: t.instanceOf(this.store["mail.message"]),
            messageRefs: t.instanceOf(Map).optional(),
            messageSelection: t.signal(t.or([t.number(), t.literal(null)])).optional(),
            onParentMessageClick: propStatic(onParentMessageClickType(this.store).optional()),
            previousMessage: t.instanceOf(this.store["mail.message"]).optional(),
            showDates: t.boolean().optional(true),
            squashed: t.boolean().optional(),
            thread: t.instanceOf(this.store["mail.thread"]).optional(),
        });
        this.popover = usePopover(this.constructor.components.Popover, { position: "top" });
        this.state = proxy({
            shouldRenderActions: false,
            isHovered: false,
            isClicked: false,
            expandOptions: false,
            emailHeaderOpen: false,
            isBodyExpanded: false,
            isBodyOverflowing: false,
        });
        this.rootRef = signal.ref(HTMLDivElement);
        this.rightClickMenu = useRightClickMenu(this.rootRef, {
            extraMenuProps: () => ({ message: this.message, thread: this.props.thread }),
            onClose: () => this.props.messageSelection?.set(null),
            onContextMenu: (...args) => this.onContextMenu(...args),
        });
        this.coreRef = signal.ref(HTMLDivElement);
        if (isMobileOS()) {
            useLongPress(this.rootRef, {
                action: () => this.openMobileActions(),
                predicate: () => !this.isEditing,
            });
            useSwipe(this.coreRef, {
                action: () => {
                    if (this.message.notEq(this.props.thread?.composer.replyToMessage)) {
                        this.getMessageActions().get("reply-to").onSelected();
                    }
                },
                predicate: () => this.canSwipeToReply,
            });
        }
        useForwardRefsToParent("messageRefs", (props) => props.message.id, this.rootRef);
        this.messageBody = signal.ref(HTMLDivElement);
        this.messageContentRef = signal.ref(HTMLDivElement);
        this.richBodyRef = signal.ref(HTMLDivElement);
        this.shadowBody = signal.ref(HTMLDivElement);
        this.shadowRoot = signal(null, { type: t.ref(ShadowRoot) });
        this.dialog = usePlugin(DialogPlugin);
        this.ui = usePlugin(UIPlugin);
        this.recordLink = usePlugin(RecordLinkPlugin);
        this.messageSearch = useMaybePlugin(MessageSearchPlugin);
        this.maybeHighlight = useSearchHighlight();
        this.openReactionMenu = this.openReactionMenu.bind(this);
        this.optionsDropdown = useDropdownState();
        this.isActive = computed(() => Boolean(this._isActive));
        useOnChange(
            () => [this.shadowBody()],
            (shadowBody) => {
                if (shadowBody) {
                    this.shadowRoot.set(shadowBody.attachShadow({ mode: "open" }));
                    const color = this.store.isOdooWhiteTheme ? "dark" : "white";
                    loadCssFromBundle(this.shadowRoot(), "mail.assets_message_email");
                    const shadowStyle = document.createElement("style");
                    shadowStyle.textContent = `
                    * {
                        color: ${color} !important;
                    }
                    *:not(.o-mail-ellipsis) {
                        background-color: transparent !important;
                    }
                    a, a * {
                        color: ${this.constructor.SHADOW_LINK_COLOR} !important;
                    }
                    a:hover, a *:hover {
                        color: ${this.constructor.SHADOW_LINK_HOVER_COLOR} !important;
                    }
                    .o-mail-Message-searchHighlight {
                        background: ${this.constructor.SHADOW_HIGHLIGHT_COLOR} !important;
                    }
                `;
                    if (!this.store.isOdooWhiteTheme) {
                        this.shadowRoot().appendChild(shadowStyle);
                    }
                    if (isMobileOS()) {
                        // Equivalent to .o-disable-safari-native-long-press
                        const touchCalloutStyle = document.createElement("style");
                        touchCalloutStyle.textContent = `
                        * {
                            -webkit-touch-callout: none !important;
                            -webkit-user-select: none !important;
                            user-select: none !important;
                        }
                    `;
                        this.shadowRoot().appendChild(touchCalloutStyle);
                    }
                    const ellipsisStyle = document.createElement("style");
                    ellipsisStyle.textContent = `
                    .o-mail-ellipsis {
                        min-width: 2.7ch;
                        background-color: ButtonFace;
                        border-radius: 50rem;
                        border: 0;
                        display: block
                        font: -moz-button;
                        font-size: .75rem;
                        font-weight: 500;
                        line-height: 1.1;
                        cursor: pointer;
                        padding: 0 4px;
                        vertical-align: top;
                        color #ffffff;
                        text-decoration: none;
                        text-align: center;
                        &:hover {
                            background-color: -moz-buttonhoverface;
                        }
                    }
                `;
                    this.shadowRoot().appendChild(ellipsisStyle);
                }
            }
        );
        useOnChange(
            () => [
                this.shadowRoot(),
                this.message.showTranslation,
                this.message.richTranslationValue,
                this.messageSearch?.searchTerm(),
                this.message.richBody,
                this.isEditing,
            ],
            (shadowRoot) => {
                if (shadowRoot) {
                    const bodyEl = createElementWithContent(
                        "span",
                        this.message.showTranslation
                            ? this.message.richTranslationValue
                            : this.maybeHighlight(this.message.richBody)
                    );
                    const roots = this.prepareMessageBody(bodyEl) ?? [];
                    shadowRoot.appendChild(bodyEl);
                    return () => {
                        for (const root of roots) {
                            root.destroy();
                        }
                        shadowRoot.removeChild(bodyEl);
                    };
                }
            }
        );
        useOnChange(
            () => [this.richBodyRef(), this.message.richBody],
            (richBodyEl) => {
                this.state.isBodyOverflowing = false;
                if (!richBodyEl || !this.isBodyCollapsible) {
                    return;
                }
                // the browser hides the extra lines, only measure to know if "Read More" is needed
                const observer = new ResizeObserver(() => {
                    // the label takes room in the last line, measure without it
                    delete richBodyEl.dataset.edited;
                    if (this.state.isBodyExpanded) {
                        const classes = ["o_line_clamp", `o_line_clamp_${this.bodyClampLines}`];
                        richBodyEl.classList.add(...classes);
                        const { clientHeight, scrollHeight } = richBodyEl;
                        this.state.isBodyOverflowing = scrollHeight > clientHeight;
                        richBodyEl.classList.remove(...classes);
                    }
                    if (this.isBodyClamped) {
                        const { clientHeight, scrollHeight } = richBodyEl;
                        this.state.isBodyOverflowing = scrollHeight > clientHeight;
                        if (this.state.isBodyOverflowing && this.message.edited) {
                            const { bottom } = richBodyEl.getBoundingClientRect();
                            const blockEl = richBodyEl.querySelector(
                                "table, pre, img, h1, h2, h3, h4, h5, h6"
                            );
                            const isBlockVisible =
                                blockEl?.getBoundingClientRect().top < bottom - 1;
                            richBodyEl.style.setProperty("--clamped-height", `${clientHeight}px`);
                            // no regular text line to share, the label goes next to "Read More"
                            richBodyEl.dataset.edited = isBlockVisible ? "" : _t("(edited)");
                            this.measureEditedGap(richBodyEl);
                        }
                    }
                    // only this message re-renders, not the thread, re-apply the kept scroll position
                    if (this.state.isBodyOverflowing) {
                        this.ancestors.inThread?.onImageLoaded();
                    }
                    if (this.isCollapsing) {
                        this.isCollapsing = false;
                        richBodyEl.scrollIntoView({ block: "nearest" });
                    }
                });
                observer.observe(richBodyEl);
                return () => observer.disconnect();
            }
        );
        // prepared on the patched body: it renders the content these dependencies describe
        let preparedFor;
        let bodyRoots = [];
        const destroyBodyRoots = () => {
            for (const root of bodyRoots) {
                root.destroy();
            }
            bodyRoots = [];
        };
        const prepareRenderedBody = () => {
            const current = {
                isEditing: this.isEditing,
                richBody: this.message.richBody,
                searchTerm: this.messageSearch?.searchTerm(),
                bodyEl: this.messageBody(),
            };
            if (shallowEqual(current, preparedFor)) {
                return;
            }
            preparedFor = current;
            destroyBodyRoots();
            bodyRoots = this.isEditing ? [] : this.prepareMessageBody(this.messageBody()) ?? [];
        };
        onMounted(prepareRenderedBody);
        onPatched(prepareRenderedBody);
        onWillUnmount(destroyBodyRoots);
        // e.g. a notification fails once the message is shown
        useOnChange(
            () => this.message.notification_ids.map((n) => n.notification_status),
            () => !this.isEditing && this.renderPartnerMentionStates(this.messageBody()),
            { initialRun: false }
        );
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent({ action, inline }) {
        if (!inline) {
            return undefined;
        }
        if (action.id === "reaction" && !isMobileOS()) {
            return QuickReactionAction;
        }
        return action.definition.isMoreAction ? MoreMessageInlineAction : CircleInlineAction;
    }

    /**
     * The menu of "Expand" opens beside the message, away from its side.
     *
     * @type {import("@mail/core/common/action").PanelContainer}
     */
    get actionPanelContainer() {
        const side = this.isAlignedRight ? "left" : "right";
        return {
            type: PANEL_CONTAINER_TYPE.DROPDOWN,
            menuClass: "o-mail-Message-moreMenu",
            position: `${side}-${this.message.threadAsNewest ? "end" : "start"}`,
        };
    }

    /** Creates the actions of this message on first use. */
    getMessageActions() {
        this._messageActions ??= untrack(() =>
            this.scope.run(() => useMessageActions(this.messageActionsParams))
        );
        return this._messageActions;
    }

    get messageActionsParams() {
        return {
            closeMenu: () => this.optionsDropdown.close(),
            message: () => this.message,
            messageActive: () => this.isActive(),
            rootRef: this.rootRef,
            thread: () => this.props.thread,
        };
    }

    // components have no getter memoization: explicit computeds, so each
    // piece re-runs only when its deps change and keeps a stable identity
    quickActions = computedShallowEqual(() => {
        const allActions = this.getMessageActions().actions;
        return allActions.slice(
            0,
            allActions.length > this.quickActionCount
                ? this.quickActionCount - 1
                : this.quickActionCount
        );
    });

    moreMenuActions = computedShallowEqual(() => {
        const allActions = this.getMessageActions().actions;
        return allActions.length > this.quickActionCount
            ? allActions.slice(this.quickActionCount - 1)
            : false;
    });

    moreAction = computed(() => {
        const moreActions = this.moreMenuActions();
        return moreActions?.length
            ? this.getMessageActions().more(this.messageActionsParams, {
                  actions: moreActions,
                  name: _t("Expand"),
              })
            : undefined;
    });

    actions = computedShallowEqual(() => {
        const moreAction = this.moreAction();
        const actions = moreAction
            ? [...this.quickActions(), moreAction]
            : [...this.quickActions()];
        if (this.isAlignedRight) {
            actions.reverse();
        }
        return actions;
    });

    isSelected = computed(() => this.props.messageSelection?.() === this.props.message.id);

    /** Meant to be patched: whether a long body is collapsed behind "Read More". */
    get isBodyCollapsible() {
        return this.message.isBodyCollapsible;
    }

    /** Meant to be patched: the number of lines a collapsed body shows. */
    get bodyClampLines() {
        return 10;
    }

    /** Measures the empty room before "(edited)", so that the CSS moves it next to the text. */
    measureEditedGap(richBodyEl) {
        const editedEl = richBodyEl.querySelector(".o-mail-Message-edited");
        if (!editedEl) {
            return;
        }
        richBodyEl.style.setProperty("--edited-gap", "0px");
        const label = editedEl.getBoundingClientRect();
        const isRtl = getComputedStyle(richBodyEl).direction === "rtl";
        const walker = document.createTreeWalker(richBodyEl, NodeFilter.SHOW_TEXT);
        const range = document.createRange();
        const gaps = [];
        while (walker.nextNode()) {
            if (editedEl.contains(walker.currentNode)) {
                continue;
            }
            range.selectNode(walker.currentNode);
            for (const line of range.getClientRects()) {
                if (line.top < label.bottom && line.bottom > label.top) {
                    gaps.push(isRtl ? line.left - label.right : label.left - line.right);
                }
            }
        }
        if (gaps.length) {
            richBodyEl.style.setProperty("--edited-gap", `${Math.min(...gaps)}px`);
        }
    }

    get isBodyClamped() {
        return (
            this.isBodyCollapsible &&
            !this.state.isBodyExpanded &&
            !this.messageSearch?.searchTerm()
        );
    }

    get attClass() {
        return {
            "user-select-none o-disable-safari-native-long-press o-isMobileOS": isMobileOS(),
            [this.props.className]: true,
            "o-selfAuthored": this.message.isSelfAuthored && !this.ancestors.inMessageCardList,
            "o-selected":
                this.props.message.composerAsReplyToMessage?.thread.eq(this.props.thread) ||
                this.isSelected(),
            "o-squashed": this.props.squashed,
            "mt-2": !this.props.squashed && this.props.thread && !this.ancestors.inMessageCardList,
            "px-1": this.ancestors.inChatWindow,
            "o-actionMenuMobileOpen": this.ui.isSmall() && this.optionsDropdown.isOpen,
            "o-editing": this.isEditing,
        };
    }

    get authorAvatarAttClass() {
        return {
            "object-fit-contain": this.props.message.author_id?.is_company,
            "object-fit-cover": !this.props.message.author_id?.is_company,
        };
    }

    /** @type {string} */
    get authorNameStyle() {
        const color = this.message.authorRoleColor;
        if (!/^[A-F0-9]{6}$/i.test(color)) {
            return "";
        }
        return `color: #${color};`;
    }

    get deliveryFailureText() {
        return this.message.failureNotifications.length > 0
            ? _t("Click to see delivery errors")
            : "";
    }

    get isEditing() {
        return !this.props.isReadOnly() && this.props.message.composer;
    }

    get message() {
        return this.props.message;
    }

    get attachmentGroups() {
        return groupAttachments(this.message.extra_body_attachment_ids);
    }

    get uploadProgressPercent() {
        return Math.round(this.message.uploadProgress * 100);
    }

    get uploadProgressText() {
        return _t("Uploading... %(progress)s", { progress: `${this.uploadProgressPercent}%` });
    }

    get showTextVisually() {
        return (
            !this.message.linkPreviewSquash &&
            (this.message.hasTextContent ||
                this.message.subtype_id?.description ||
                this.message.isEmpty)
        );
    }

    get bodyAttClass() {
        const isNoteVisual = this.message.isNote || this.message.message_type === "notification";
        return {
            "p-1": isNoteVisual,
            "fs-1": !this.isEditing && !this.ancestors.inChatter && this.message.onlyEmojis,
            "mb-0": !isNoteVisual,
            "py-2": !isNoteVisual && !this.isEditing && this.showTextVisually,
            "pt-2 pb-1": !isNoteVisual && this.isEditing,
            "o-note": isNoteVisual,
            "o-rounded-bubble": this.props.squashed,
            "align-self-start o-rounded-end-bubble o-rounded-bottom-bubble":
                !this.isEditing && !isNoteVisual && !this.props.squashed,
            "flex-grow-1": this.isEditing,
            o_track: this.message.message_type === "tracking",
        };
    }

    get richBodyAttClass() {
        return { [`o_line_clamp o_line_clamp_${this.bodyClampLines}`]: this.isBodyClamped };
    }

    get headerAttClass() {
        return { "mb-1": !this.message.isNote };
    }

    get contentContainerAttClass() {
        return { "flex-row-reverse": this.isAlignedRight };
    }

    get textContentAttClass() {
        return { "w-100": this.isEditing };
    }

    get bubbleColorAttClass() {
        return {
            "o-blue": this.message.bubbleColor === "blue",
            "o-green": this.message.bubbleColor === "green",
            "o-orange": this.message.bubbleColor === "orange",
        };
    }

    get bubbleTailAttClass() {
        return this.bubbleColorAttClass;
    }

    get bubbleAttClass() {
        return {
            "o-rounded-bubble": this.props.squashed,
            "o-rounded-bottom-bubble": !this.props.squashed,
            "o-rounded-start-bubble": !this.props.squashed && this.isAlignedRight,
            "o-rounded-end-bubble": !this.props.squashed && !this.isAlignedRight,
            ...this.bubbleColorAttClass,
        };
    }

    get actionsAttClass() {
        return {
            "start-0": this.isAlignedRight,
            "o-mt-0_5": this.message.bubbleColor && !this.isMobileOS,
            "my-n2": !this.message.bubbleColor && !this.isMobileOS,
            "gap-1": this.isMobileOS,
            "mx-1": !this.isMobileOS,
            invisible: !this.isActive() && !this.isMobileOS,
            "o-expanded": this.optionsDropdown.isOpen,
        };
    }

    /** Max amount of quick actions, including "..." */
    get quickActionCount() {
        if (isMobileOS()) {
            return 1;
        }
        return 2;
    }

    get showSubtypeDescription() {
        return (
            this.message.subtype_id?.description &&
            this.message.subtype_id.description.toLowerCase() !==
                this.message.bodyTextContentInline.toLowerCase()
        );
    }

    get messageTypeText() {
        if (this.props.message.message_type === "notification") {
            return _t("System notification");
        }
        if (this.props.message.message_type === "auto_comment") {
            return _t("Automated message");
        }
        if (this.props.message.message_type === "out_of_office") {
            return _t("Out-of-office message");
        }
        if (
            !this.props.message.isDiscussion &&
            this.props.message.message_type !== "user_notification"
        ) {
            return _t("Note");
        }
        return _t("Message");
    }

    /** The getter of the isActive. Meant to be patched */
    get _isActive() {
        return (
            this.state.isHovered ||
            this.state.isClicked ||
            (this.state.shouldRenderActions && Boolean(this.moreAction()?.isActive))
        );
    }

    get isAlignedRight() {
        return Boolean(
            this.ancestors.inChatWindow &&
                this.props.message.isSelfAuthored &&
                !this.ancestors.inMessageCardList
        );
    }

    get isMobileOS() {
        return isMobileOS();
    }

    get translatedFromText() {
        return _t("(Translated from: %(language)s)", { language: this.message.translationSource });
    }

    get translationFailureText() {
        return _t("(Translation Failure: %(error)s)", { error: this.message.translationErrors });
    }

    onMouseenter() {
        this.state.shouldRenderActions = true;
        this.state.isHovered = true;
    }

    onMouseleave() {
        this.state.isHovered = false;
        this.state.isClicked = null;
    }

    /**
     * @returns {boolean}
     */
    get shouldDisplayAuthorName() {
        if (!this.ancestors.inChatWindow || this.ancestors.inMessageCardList) {
            return true;
        }
        if (this.message.isSelfAuthored) {
            return false;
        }
        if (this.props.thread.channel?.channel_type === "chat") {
            return false;
        }
        return true;
    }

    /** @param {import("models").Attachment[]} attachments */
    async onClickAttachmentUnlink(attachments) {
        await this.store.removeAttachments(attachments);
        if (this.message.hasPostFailed) {
            this.message.thread.updateUploadFailure(this.message);
        } else if (this.message.isWaitingToPost && !this.message.attachment_ids.length) {
            this.message.delete();
        }
    }

    onClickCancelUpload() {
        return this.store.removeAttachments(
            this.message.attachment_ids.filter(({ uploading }) => uploading)
        );
    }

    onClickReadMore() {
        // the lines being read stay in place, even at the end of the thread
        this.ancestors.inThread?.keepScrollPosition();
        this.isCollapsing = this.state.isBodyExpanded;
        this.state.isBodyExpanded = !this.state.isBodyExpanded;
    }

    onScrollRichBody(ev) {
        if (this.isBodyClamped && ev.target.scrollTop > 0) {
            this.onClickReadMore();
        }
    }

    /**
     * @param {MouseEvent} ev
     */
    async onClick(ev) {
        if (this.store.handleClickOnLink(ev, this.props.thread, this.message)) {
            return;
        }
        if (
            !isEventHandled(ev, "Message.ClickAuthor") &&
            !isEventHandled(ev, "Message.ClickFailure")
        ) {
            if (this.state.isClicked) {
                this.state.isClicked = false;
            } else {
                this.state.shouldRenderActions = true;
                this.state.isClicked = true;
                document.body.addEventListener(
                    "click",
                    () => {
                        this.state.isClicked = false;
                    },
                    { capture: true, once: true }
                );
            }
        }
    }

    onContextMenu(ev) {
        if (isMobileOS()) {
            // Mobile OS long press is handled with useLongPress()
            return;
        }
        if (!this.hasActions || ev.composedPath()[0].closest("a")) {
            return;
        }
        if (!this.rightClickMenu.open(ev)) {
            return;
        }
        this.onOpenRightClickMenu(ev);
    }

    onOpenRightClickMenu() {
        this.props.messageSelection?.set(this.props.message.id);
    }

    /** @param {HTMLElement} bodyEl */
    prepareMessageBody(bodyEl) {
        if (!bodyEl) {
            return;
        }
        const editedEl = bodyEl.querySelector(".o-mail-Message-edited");
        editedEl?.replaceChildren(
            renderToElement("mail.Message.edited", { message: this.message })
        );
        const channelLinks = bodyEl.querySelectorAll("a.o_channel_redirect");
        this.store.handleValidChannelMention(Array.from(channelLinks));
        this.recordLink.renderRecordLinks(bodyEl.querySelectorAll(RECORD_LINK_SELECTOR));
        this.renderBodyPartnerMentions(bodyEl);
        return this.renderEmbeddedCodeBlocks(bodyEl);
    }

    /** @param {HTMLElement} [bodyEl] */
    renderBodyPartnerMentions(bodyEl) {
        // the email-like body is in a shadow root, without the style of the mentions
        if (!bodyEl || this.message.hasEmailLikeBody) {
            return;
        }
        this.store.renderPartnerMentions(bodyEl);
        this.renderPartnerMentionStates(bodyEl);
    }

    /** @param {HTMLElement} [bodyEl] */
    renderPartnerMentionStates(bodyEl) {
        for (const mentionEl of bodyEl?.querySelectorAll(".o-mail-partnerMention") ?? []) {
            renderPartnerMentionState(
                mentionEl,
                this.message.getPartnerNotification(Number(mentionEl.dataset.oeId))
            );
        }
    }

    /**
     * Copies the selected text without the avatars of the partner mentions.
     *
     * @param {ClipboardEvent} ev
     */
    onCopyBody(ev) {
        const selection = document.getSelection();
        if (ev.defaultPrevented || !selection.rangeCount) {
            return;
        }
        const fragment = selection.getRangeAt(0).cloneContents();
        if (!fragment.querySelector(".o-mail-partnerMention")) {
            return;
        }
        const containerEl = document.createElement("div");
        containerEl.append(unrenderPartnerMentions(fragment));
        ev.clipboardData.setData("text/html", containerEl.innerHTML);
        // the mentions are not selectable, so the selected text would leave them out
        const mentionEls = ev.currentTarget.querySelectorAll(".o-mail-partnerMention");
        mentionEls.forEach((mentionEl) => (mentionEl.style.userSelect = "text"));
        ev.clipboardData.setData("text/plain", selection.toString());
        mentionEls.forEach((mentionEl) => mentionEl.style.removeProperty("user-select"));
        ev.preventDefault();
    }

    /** @param {HTMLElement} bodyEl */
    renderEmbeddedCodeBlocks(bodyEl) {
        if (this.message.hasEmailLikeBody) {
            return [];
        }
        const { name, Component, getProps } = readonlySyntaxHighlightingEmbedding;
        const selector = `[data-embedded='${name}']`;
        const embeddedElements = [...bodyEl.querySelectorAll(selector)];
        if (bodyEl.matches(selector)) {
            embeddedElements.unshift(bodyEl);
        }
        const roots = [];
        for (const el of embeddedElements) {
            if (el.dataset.embeddedMounted === "1") {
                continue;
            }
            // getProps(el) for readonly syntax highlighting reads the current host content
            // from the pre node. If call replaceChildren() first, that content is gone,
            // so value becomes empty and highlighting loses the original code text.
            const props = getProps(el);
            const { root, mountPromise } = this.rootComponents.mount(
                Component,
                el,
                props,
                this.env,
                {
                    onBeforeComplete: () => {
                        if (!el.isConnected) {
                            return false;
                        }
                        el.dataset.embeddedMounted = "1";
                    },
                }
            );
            // Don't show mounting errors as they will happen often when the host
            // is disconnected from the DOM because of a patch
            mountPromise.catch();
            roots.push(root);
        }
        return roots;
    }

    getAuthorAttClass() {
        return {
            "o-hasRoleColor": Boolean(this.authorNameStyle),
            "opacity-50": this.message.isPending,
        };
    }

    getAvatarContainerAttClass() {
        return {
            "opacity-50": this.message.isPending,
            "o-inChatWindow": this.ancestors.inChatWindow,
        };
    }

    getCoreAttClass() {
        return {};
    }

    getSidebarAttClass() {
        return {
            "align-items-start": !this.isAlignedRight,
            "o-inChatWindow": this.ancestors.inChatWindow,
        };
    }

    getContentAttClass() {
        return { "flex-grow-1": this.isEditing };
    }

    exitEditMode() {
        this.message.exitEditMode();
    }

    onClickNotification(ev) {
        if (this.message.failureNotifications.length > 0) {
            markEventHandled(ev, "Message.ClickFailure");
        }
        this.popover.open(ev.target, { message: this.message });
    }

    /** @param {MouseEvent} [ev] */
    openMobileActions(ev) {
        if (!isMobileOS()) {
            return;
        }
        ev?.stopPropagation();
        this.optionsDropdown.open();
    }

    /** @type {ReturnType<typeof import("@mail/core/common/message_reaction_list").openReactionMenuType>["type"]} */
    openReactionMenu(reaction) {
        this.dialog.add(
            MessageReactionMenu,
            { message: this.props.message, initialReaction: reaction },
            { rootRef: this.rootRef }
        );
    }

    get showSubject() {
        return (
            this.message.subject &&
            !this.message.isSubjectSimilarToThreadName &&
            !this.message.isSubjectDefault
        );
    }

    get hasActions() {
        return this.props.hasActions && this.message.hasActions && !this.isEditing;
    }

    get canSwipeToReply() {
        return this.hasActions && Boolean(this.getMessageActions().get("reply-to"));
    }
}

discussComponentRegistry.add("Message", Message);
