import { PANEL_CONTAINER_TYPE } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";
import { LazyComposer } from "@mail/core/common/lazy_composer";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { Thread } from "@mail/core/common/thread";
import { AutoresizeInput } from "@mail/core/common/autoresize_input";
import { CountryFlag } from "@mail/core/common/country_flag";
import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { RenameThreadPlugin } from "@mail/core/common/rename_thread_plugin";
import { useThreadActions } from "@mail/core/common/thread_actions";
import { CHAT_WINDOW_LIMITS } from "@mail/core/common/chat_window_model";
import { useMoveResize } from "@mail/core/common/move_resize/move_resize";
import { ResizeHandles } from "@mail/core/common/move_resize/resize_handles";
import { useHover } from "@mail/utils/common/hooks";
import { isEventHandled } from "@web/core/utils/misc";

import {
    Component,
    computed,
    providePlugins,
    proxy,
    signal,
    t,
    useProps,
    usePlugin,
} from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useBackButton, useService } from "@web/core/utils/hooks";
import { Typing } from "@mail/discuss/typing/common/typing";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { getActiveHotkey, isEditableTarget } from "@web/core/hotkeys/hotkey_utils";
import { isMobileOS } from "@web/core/browser/feature_detection";

/** @typedef {import("@mail/core/common/move_resize/move_resize").BoxLimits} BoxLimits */
/** @typedef {import("@mail/core/common/move_resize/move_resize").Rect} Rect */
/** @typedef {import("@mail/core/common/move_resize/move_resize").ResizeEdges} ResizeEdges */

export class ChatWindow extends Component {
    static components = {
        ActionList,
        CountryFlag,
        DiscussAvatar,
        Dropdown,
        Thread,
        Composer: LazyComposer,
        AutoresizeInput,
        ResizeHandles,
        Typing,
    };
    static template = "mail.ChatWindow";

    actionsMenuButtonRef = signal.ref();
    parentChannelRef = signal.ref();
    needactionCounterRef = signal.ref();
    composerHiddenContainerRef = signal.ref();
    rootRef = signal.ref();
    resizeFrameRef = signal.ref();

    setup() {
        super.setup(...arguments);
        this.ancestors = useAncestors({ inChatWindow: true });
        this.store = useService("mail.store");
        this.props = useProps({
            chatWindow: t.instanceOf(this.store.ChatWindow),
            right: t.number().optional(),
        });
        providePlugins([RenameThreadPlugin]);
        providePlugins([MessageHighlightPlugin], { thread: () => this.channel?.thread });
        this.editingName = usePlugin(RenameThreadPlugin).editingName;
        this.state = proxy({
            actionsMenuOpened: false,
            jumpThreadPresent: 0,
        });
        this.ui = usePlugin(UIPlugin);
        this.chatWindowContentRef = signal.ref(HTMLDivElement);
        this.threadActions = useThreadActions({ thread: () => this.channel?.thread });
        this.quickActionsList = computed(() =>
            this.threadActions.partition.quick.slice(0, this.ui.isSmall() ? 2 : 4).reverse()
        );
        this.dropdownActionsList = computed(() => {
            const partition = this.threadActions.partition;
            const quickInDropdown = partition.quick.slice(this.ui.isSmall() ? 2 : 4);
            return [quickInDropdown, partition.other, ...partition.group];
        });
        this.actionsMenuButtonHover = useHover(this.actionsMenuButtonRef);
        this.parentChannelHover = useHover(this.parentChannelRef);
        this.isMobileOS = isMobileOS();
        this.channelDisplayName = computed(() => this.props.chatWindow.channel?.displayName);
        useBackButton(() => this.close());
        this.moveResize = useMoveResize({
            ref: this.rootRef,
            getLimits: () => this.getMoveResizeLimits(),
            onChange: (rect, { edges }) => this.onMoveResizeChange(rect, edges),
            onEnd: (rect, { edges }) => this.onMoveResizeEnd(rect, edges),
        });
        /**
         * A window in the row keeps its bottom on the screen edge and its side next to its
         * neighbour.
         *
         * @type {() => ResizeEdges[]}
         */
        this.resizeEdges = computed(() => {
            if (this.ui.isSmall()) {
                return [];
            }
            if (this.props.chatWindow.isMovedOutOfRow) {
                return ["n", "e", "s", "w", "ne", "nw", "se", "sw"];
            }
            return localization.direction === "rtl" ? ["n", "e", "ne"] : ["n", "w", "nw"];
        });
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent() {}

    /** @type {import("@mail/core/common/action_list").GetPanelContainer} */
    getPanelContainer({ action }) {
        if (action.definition.panel?.component.menu) {
            return { type: PANEL_CONTAINER_TYPE.DROPDOWN, position: "bottom-end" };
        }
    }

    get autofocusComposer() {
        if (this.isMobileOS || this.channel.composerDisabled || this.channel.composerHidden) {
            return undefined;
        }
        return this.props.chatWindow.autofocus;
    }

    get autofocusThread() {
        if (this.isMobileOS || this.channel.composerDisabled || this.channel.composerHidden) {
            return this.props.chatWindow.autofocus;
        }
        return undefined;
    }

    get hasActionsMenu() {
        const partition = this.threadActions.partition;
        return (
            partition.group.length > 0 ||
            partition.other.length > 0 ||
            (this.ui.isSmall() && partition.quick.length > 2) ||
            (!this.ui.isSmall() && partition.quick.length > 3)
        );
    }

    get channel() {
        return this.props.chatWindow.channel;
    }

    get attClass() {
        return {
            "w-100 h-100 o-mobile": this.ui.isSmall(),
            "mb-2": !this.ui.isSmall() && !this.props.chatWindow.isMovedOutOfRow,
            "o-movedOutOfRow": this.props.chatWindow.isMovedOutOfRow,
            "o-inFront": this.props.chatWindow.eq(this.store.chatHub.frontWindow),
            "o-highlighted": this.props.chatWindow.highlighted,
        };
    }

    get threadAvatarAttClass() {
        return {
            "py-1": !(this.threadActions.actions.length > 3),
            "py-2": this.threadActions.actions.length <= 3,
            "ps-2": !this.hasActionsMenu,
        };
    }

    /** Whether an extra line is shown below the display name in the header. */
    get hasNameSubline() {
        return Boolean(this.channel?.correspondent?.partner_id?.statusSubtitle());
    }

    get displayNameFontSizeClass() {
        if (this.hasNameSubline) {
            return this.ui.isSmall() ? "fs-5" : "fs-6";
        }
        return this.ui.isSmall() ? "fs-4" : "fs-5";
    }

    /** @returns {BoxLimits} a window in the row grows up to the width its neighbours leave */
    getMoveResizeLimits() {
        const chatWindow = this.props.chatWindow;
        if (chatWindow.isMovedOutOfRow) {
            return CHAT_WINDOW_LIMITS;
        }
        const maxWidth = Math.min(
            CHAT_WINDOW_LIMITS.maxWidth,
            Math.max(chatWindow.widthInRow, this.store.chatHub.maxWidthInRow(chatWindow))
        );
        return { ...CHAT_WINDOW_LIMITS, maxWidth };
    }

    get style() {
        const chatWindow = this.props.chatWindow;
        if (chatWindow.isMovedOutOfRow) {
            const { left, top, width, height } = chatWindow.rectOutOfRow;
            return `left: ${left}px; top: ${top}px; width: ${width}px; height: ${height}px; right: auto; bottom: auto;`;
        }
        const textDirection = localization.direction;
        const offsetFrom = textDirection === "rtl" ? "left" : "right";
        const visibleOffset = this.ui.isSmall() ? 0 : this.props.right;
        const oppositeFrom = offsetFrom === "right" ? "left" : "right";
        let style = `${offsetFrom}: ${visibleOffset}px; ${oppositeFrom}: auto;`;
        if (chatWindow.sizeOnScreen && !this.ui.isSmall()) {
            const { width, height } = chatWindow.sizeOnScreen;
            style += ` width: ${width}px; height: ${height}px;`;
        }
        return style;
    }

    /** @param {PointerEvent} ev */
    onHeaderPointerdown(ev) {
        if (
            this.ui.isSmall() ||
            this.editingName() ||
            this.props.chatWindow.actionsDisabled ||
            ev.target.closest("input, textarea, [contenteditable]")
        ) {
            return;
        }
        this.moveResize.move(ev);
    }

    /**
     * @param {PointerEvent} ev
     * @param {ResizeEdges} edges
     */
    onResizeStart(ev, edges) {
        this.moveResize.resize(ev, edges);
    }

    /**
     * @param {Rect} rect
     * @param {ResizeEdges|null} edges
     */
    onMoveResizeChange(rect, edges) {
        if (edges && !this.props.chatWindow.isMovedOutOfRow) {
            // the neighbours in the row follow the new width
            this.props.chatWindow.size = { width: rect.width, height: rect.height };
            return;
        }
        for (const el of [this.rootRef(), this.resizeFrameRef()]) {
            Object.assign(el?.style ?? {}, {
                left: `${rect.left}px`,
                top: `${rect.top}px`,
                width: `${rect.width}px`,
                height: `${rect.height}px`,
                right: "auto",
                bottom: "auto",
                zIndex: "calc(var(--o-bs-zindex-sticky) + 3)",
            });
        }
    }

    /**
     * @param {Rect} rect
     * @param {ResizeEdges|null} edges
     */
    onMoveResizeEnd(rect, edges) {
        if (edges) {
            this.props.chatWindow.resizeTo(rect);
        } else {
            this.props.chatWindow.moveTo(rect);
        }
        // replaces the style of the drag, also when the window is back where it was rendered
        for (const el of [this.rootRef(), this.resizeFrameRef()]) {
            el?.setAttribute("style", this.style);
        }
    }

    bringToFront() {
        this.store.chatHub.frontWindow = this.props.chatWindow;
    }

    onKeydown(ev) {
        const hotkey = getActiveHotkey(ev);
        if (
            hotkey === "control+arrowdown" &&
            !ev.target.closest(".o-mail-Message") &&
            ev.currentTarget.querySelector(".o-mail-Thread-jumpPresent:enabled")
        ) {
            return;
        }
        if (ev.key === "Escape" && this.threadActions.panelAction) {
            this.threadActions.panelAction.closePanel();
            ev.stopPropagation();
            return;
        }
        if (ev.target.closest(".o-dropdown") || ev.target.closest(".o-dropdown--menu")) {
            return;
        }
        // the hotkeys of an editable reach the hotkey service
        if (
            isEditableTarget(ev.target) &&
            !hotkey.startsWith("alt") &&
            !["control+k", "escape", "tab"].includes(hotkey)
        ) {
            return;
        }
        ev.stopPropagation(); // not letting home menu steal my CTRL-C
        switch (hotkey) {
            case "escape":
                if (
                    isEventHandled(ev, "NavigableList.close") ||
                    isEventHandled(ev, "Composer.discard")
                ) {
                    return;
                }
                if (this.editingName()) {
                    this.editingName.set(false);
                    return;
                }
                this.close({ escape: true });
                break;
            case "tab": {
                const index = this.store.chatHub.opened.findIndex((cw) =>
                    cw.eq(this.props.chatWindow)
                );
                if (index === this.store.chatHub.opened.length - 1) {
                    this.store.chatHub.opened[0].focus({ jumpToNewMessage: true });
                } else {
                    this.store.chatHub.opened[index + 1].focus({ jumpToNewMessage: true });
                }
                break;
            }
            case "control+k":
                this.store.env.services.command.openMainPalette({ searchValue: "@" });
                ev.preventDefault();
                break;
        }
    }

    onClickHeader(ev) {
        if (
            this.state.actionsMenuOpened ||
            this.ui.isSmall() ||
            this.editingName() ||
            this.props.chatWindow.actionsDisabled ||
            isEventHandled(ev, "Action.onSelected")
        ) {
            return;
        }
        this.props.chatWindow.fold();
    }

    close(options) {
        this.props.chatWindow.requestClose(options);
    }

    get actionsMenuTitleText() {
        return _t("Open Actions Menu");
    }

    async renameChannel(name) {
        await this.channel.rename(name);
        this.editingName.set(false);
    }

    onActionsMenuStateChanged(isOpen) {
        this.state.actionsMenuOpened = isOpen;
    }
    get showBlankBeforeComposerHiddenText() {
        return true;
    }
}
