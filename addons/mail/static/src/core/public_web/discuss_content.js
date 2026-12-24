import {
    Component,
    computed,
    onPatched,
    proxy,
    signal,
    types,
    untrack,
    useEffect,
    useOnChange,
    usePlugin,
    useScope,
} from "@odoo/owl";

import { useThreadActions } from "@mail/core/common/thread_actions";
import { ActionList, CircleInlineAction } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { Thread } from "@mail/core/common/thread";
import { Composer } from "@mail/core/common/composer";
import { attClassObjectToString } from "@mail/utils/common/format";

import { UIPlugin } from "@web/core/ui/ui_plugin";
import { FileUploader } from "@web/views/fields/file_handler";
import { useService } from "@web/core/utils/hooks";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { computedShallowEqual } from "@mail/utils/common/signal";
import { ACTION_GROUP_TAGS, PANEL_CONTAINER_TYPE } from "@mail/core/common/action";

/**
 * The narrowest the conversation can be with a panel beside it, @see DiscussContent.panelPlacement
 * Wide enough for its messages to read as sentences; narrower, the panel opens over it.
 */
const MIN_CONVERSATION_WIDTH = 360;

class DiscussContentCircleAction extends CircleInlineAction {
    get classObj() {
        return { ...super.classObj, "o-mail-DiscussContentCircleAction": true };
    }
}

export class DiscussContent extends Component {
    static components = {
        ActionList,
        DiscussAvatar,
        Thread,
        Composer,
        FileUploader,
    };
    static template = "mail.DiscussContent";

    setup() {
        super.setup();
        this.ancestors = useAncestors({
            inDiscussContent: {
                getPanelContainer: (params) => this.getPanelContainer(params),
                panelWidth: () => untrack(() => this.store.discuss.panelWidth),
                /** @param {number} width */
                setPanelWidth: (width) => (this.store.discuss.panelWidth = width),
            },
        });
        this.store = useService("mail.store");
        this.props = usePropsPlus({
            channel: propStatic(
                types
                    .signal(types.instanceOf(this.store["discuss.channel"]))
                    .optional(() => signal(null))
            ),
        });
        this.ui = usePlugin(UIPlugin);
        this.rootRef = signal.ref(HTMLDivElement);
        this.panelActionsRef = signal.ref(HTMLDivElement);
        this.sidePanelRef = signal.ref(HTMLDivElement);
        this.threadAvatarRef = signal.ref(HTMLDivElement);
        this.threadActions = useThreadActions({ rootRef: this.rootRef, thread: () => this.thread });
        this.headerQuickActions = computedShallowEqual(() => this.threadActions.partition.quick);
        /** Whether the action opens a side panel and is in the group of panels. */
        const isPanelSwitcherAction = (action) =>
            action.hasPanel &&
            !action.definition.panel.component.menu &&
            !this.getPanelContainer({ action }) &&
            Boolean(
                this.threadActions.actionGroupDescriptions
                    .get(action.sequenceGroup)
                    ?.tags.includes(ACTION_GROUP_TAGS.ACTION_PANELS)
            );
        const groupedActions = computed(() =>
            this.threadActions.partition.group.toReversed().flat()
        );
        /** The non-quick actions outside the panel switcher. */
        this.headerActionsList = computedShallowEqual(() => [
            ...this.threadActions.partition.other,
            ...groupedActions().filter((action) => !isPanelSwitcherAction(action)),
        ]);
        /** The actions of the panel switcher. */
        this.headerPanelActions = computedShallowEqual(() =>
            groupedActions().filter(isPanelSwitcherAction)
        );
        this.state = proxy({ jumpThreadPresent: 0 });
        this.attClassObjectToString = attClassObjectToString;
        /** The details of the conversation, opened by a click on its name or description. */
        this.detailsAction = computed(() => this.threadActions.get("conversation-details"));
        this.threadDescription = computed(() =>
            this.thread?.channel?.allowDescription ? (this.thread.description || "").trim() : ""
        );
        useOnChange(
            () => [this.thread],
            () => this.autoOpenPanel()
        );
        /** Width of the content, the conversation and the panel beside it, once measured. */
        this.contentWidth = signal(undefined);
        useEffect(() => {
            const rootEl = this.rootRef();
            if (!rootEl) {
                return;
            }
            const observer = new ResizeObserver(() => this.contentWidth.set(rootEl.clientWidth));
            observer.observe(rootEl);
            return () => observer.disconnect();
        });
        /**
         * Where the panel is shown: beside the conversation when it leaves the conversation room to
         * be read, otherwise over it, and on small screens in place of it.
         */
        this.panelPlacement = computed(() => {
            if (this.ui.isSmall()) {
                return "replace";
            }
            const width = this.contentWidth();
            return width === undefined ||
                width - this.store.discuss.panelWidth >= MIN_CONVERSATION_WIDTH
                ? "side"
                : "over";
        });
        /** The panel on the side, kept while it narrows once closed. */
        this.sidePanelContent = signal(undefined);
        this.isSidePanelClosing = signal(false);
        /** Another panel replaces the open one: it slides in instead of widening. */
        this.isPanelSwapped = signal(false);
        useOnChange(
            () => [this.threadActions.currentPanelContent],
            (panelContent) => {
                const previous = this.sidePanelContent();
                this.isPanelSwapped.set(
                    Boolean(panelContent) &&
                        (this.isPanelSwapped() ||
                            (Boolean(previous) &&
                                !this.isSidePanelClosing() &&
                                previous.component !== panelContent.component))
                );
                if (panelContent) {
                    this.sidePanelContent.set(panelContent);
                }
                this.isSidePanelClosing.set(!panelContent && Boolean(this.sidePanelContent()));
            }
        );
        this.scope = useScope();
        onPatched(() => this.removeSidePanelOnceClosed());
        this.correspondentLocalDateTimeFormatted = computed(() =>
            this.store.localTimeIn(this.thread?.channel?.correspondent?.persona?.tz)
        );
        this.correspondentStatusSubtitle = computed(() =>
            this.thread?.channel?.channel_type === "chat"
                ? this.thread.channel.correspondent?.partner_id?.statusSubtitle()
                : undefined
        );
        // The header and the panel on the side make room for the panel actions over them.
        useEffect(() => {
            const actionsEl = this.panelActionsRef();
            const rootEl = this.rootRef();
            if (!actionsEl || !rootEl) {
                return;
            }
            const observer = new ResizeObserver(() =>
                rootEl.style.setProperty(
                    "--o-mail-DiscussContent-panelActionsWidth",
                    `${actionsEl.offsetWidth}px`
                )
            );
            observer.observe(actionsEl);
            return () => {
                observer.disconnect();
                rootEl.style.removeProperty("--o-mail-DiscussContent-panelActionsWidth");
            };
        });
    }

    /** Removes the closed panel on the side once it has narrowed, however long that lasts. */
    async removeSidePanelOnceClosed() {
        const el = this.sidePanelRef();
        if (!this.isSidePanelClosing() || (el && el === this.closingSidePanelEl)) {
            return;
        }
        if (el) {
            this.closingSidePanelEl = el;
            // Also through the transitions of an opening and closing again meanwhile.
            for (let animations; (animations = el.getAnimations()).length; ) {
                await Promise.allSettled(animations.map((animation) => animation.finished));
            }
            if (this.scope.isDestroyed()) {
                return;
            }
            this.closingSidePanelEl = undefined;
        }
        // Not opened again while it narrowed.
        if (this.isSidePanelClosing()) {
            this.isSidePanelClosing.set(false);
            this.sidePanelContent.set(undefined);
        }
    }

    /** Each conversation opens on its default panel, not on those of the previous one. */
    autoOpenPanel() {
        this.threadActions.resetPanels();
        if (!this.ui.isSmall()) {
            this.getDefaultPanelAction()?.openPanel();
        }
    }

    /** @returns {import("@mail/core/common/thread_actions").ThreadAction|undefined} */
    getDefaultPanelAction() {
        return this.store.discuss.isDetailsPanelOpenByDefault ? this.detailsAction() : undefined;
    }

    /** Opens the details of the conversation, or goes back to them from a panel they list. */
    openDetails() {
        this.detailsAction()?.openPanel();
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent() {}

    /**
     * The actions outside the panel switcher are circles without a background.
     *
     * @type {import("@mail/core/common/action_list").GetActionComponent}
     */
    getHeaderActionComponent(params) {
        return this.getActionComponent(params) ?? DiscussContentCircleAction;
    }

    /**
     * The compact panels open in a popover on their button, the others beside the conversation.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer({ action }) {
        if (action.definition.panel?.component.compact) {
            return this.panelPopover;
        }
    }

    /**
     * A popover on the button of the action, which looks like the dropdowns of Discuss.
     *
     * @returns {import("@mail/core/common/action").PanelContainer}
     */
    get panelPopover() {
        return {
            type: PANEL_CONTAINER_TYPE.POPOVER,
            popoverClass: this.store.discussDropdownMenuClass(this.ancestors),
        };
    }

    get thread() {
        return this.props.channel()?.thread || this.store.discuss.thread;
    }

    get isNotificationTabActive() {
        return Boolean(
            this.store.messagingMenu.notificationTab?.eq(this.store.discuss.sidebarState.activeTab)
        );
    }

    get showsChatLocalDateTime() {
        return (
            this.thread.channel?.channel_type === "chat" &&
            Boolean(this.correspondentLocalDateTimeFormatted())
        );
    }

    get isThreadAvatarEditable() {
        return (
            !this.thread.channel?.parent_channel_id &&
            this.thread.is_editable &&
            !this.thread.channel?.isReadonlyForSelf &&
            ["channel", "group"].includes(this.thread.channel?.channel_type)
        );
    }

    /** Whether an extra line is shown below the thread name in the header. */
    get hasHeaderSubline() {
        return this.showsChatLocalDateTime;
    }

    get threadNameAttClass() {
        return {
            "fw-bold flex-shrink-0 py-0": true,
            "fs-5": this.hasHeaderSubline,
            "fs-4": !this.hasHeaderSubline,
        };
    }

    get threadAvatarAttClass() {
        return {};
    }

    async onFileUploaded(file) {
        await this.thread.channel?.notifyAvatarToServer(file.data);
    }
}
