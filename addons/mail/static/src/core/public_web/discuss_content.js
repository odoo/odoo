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
import { AutoresizeInput } from "@mail/core/common/autoresize_input";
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

class DiscussContentCircleAction extends CircleInlineAction {
    get classObj() {
        return { ...super.classObj, "o-mail-DiscussContentCircleAction": true };
    }
}

export class DiscussContent extends Component {
    static components = {
        ActionList,
        AutoresizeInput,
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
        this.columnRef = signal.ref(HTMLDivElement);
        this.composerDropzoneRef = this.rootRef;
        this.panelActionsRef = signal.ref(HTMLDivElement);
        this.sidePanelRef = signal.ref(HTMLDivElement);
        this.threadAvatarRef = signal.ref(HTMLDivElement);
        this.threadActions = useThreadActions({ rootRef: this.rootRef, thread: () => this.thread });
        this.headerQuickActions = computedShallowEqual(() => this.threadActions.partition.quick);
        this.groupedActions = computed(() =>
            this.threadActions.partition.group.toReversed().flat()
        );
        /** The non-quick actions outside the panel switcher. */
        this.headerActionsList = computedShallowEqual(() => this.computeHeaderActionsList());
        /** The actions of the panel switcher. */
        this.headerPanelActions = computedShallowEqual(() =>
            this.groupedActions().filter((action) => this.isPanelSwitcherAction(action))
        );
        this.state = proxy({ jumpThreadPresent: 0 });
        this.attClassObjectToString = attClassObjectToString;
        this.threadDisplayName = computed(() => this.thread?.displayName);
        this.threadDescription = computed(() => this.thread?.description);
        useOnChange(
            () => [this.thread],
            () => this.autoOpenPanel()
        );
        /** The panel on the side, kept while it narrows once closed. */
        this.sidePanel = signal(undefined);
        this.isSidePanelClosing = signal(false);
        useOnChange(
            () => [this.threadActions.activePanel],
            (panel) => {
                if (panel) {
                    this.sidePanel.set(panel);
                }
                this.isSidePanelClosing.set(!panel && Boolean(this.sidePanel()));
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
            this.sidePanel.set(undefined);
        }
    }

    autoOpenPanel() {
        const memberListAction = this.threadActions.get("member-list");
        if (memberListAction && this.store.discuss.isMemberPanelOpenByDefault) {
            memberListAction.openPanel();
        }
    }

    /** @returns {import("@mail/core/common/thread_actions").ThreadAction[]} */
    computeHeaderActionsList() {
        return [
            ...this.threadActions.partition.other,
            ...this.groupedActions().filter((action) => !this.isPanelSwitcherAction(action)),
        ];
    }

    /**
     * Whether the action opens a side panel and is in the group of panels.
     *
     * @param {import("@mail/core/common/thread_actions").ThreadAction} action
     */
    isPanelSwitcherAction(action) {
        return (
            action.hasPanel &&
            !action.definition.panel.component.menu &&
            !this.getPanelContainer({ action }) &&
            Boolean(
                this.threadActions.actionGroupDescriptions
                    .get(action.sequenceGroup)
                    ?.tags.includes(ACTION_GROUP_TAGS.ACTION_PANELS)
            )
        );
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent() {}

    /**
     * The actions outside the panel switcher are circles without a background.
     *
     * @type {import("@mail/core/common/action_list").GetActionComponent}
     */
    getHeaderActionComponent(params) {
        if (!params.inline) {
            return undefined;
        }
        return this.getActionComponent(params) ?? DiscussContentCircleAction;
    }

    /**
     * The compact panels open in a popover on their button, the others beside the conversation.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer({ action }) {
        switch (action.id) {
            case "notification-settings":
                return { ...this.panelPopover, fixedPosition: true, position: "bottom-end" };
        }
        if (action.definition.panel?.component.compact) {
            return this.panelPopover;
        }
    }

    showsActionPanelSwitcher() {
        return this.headerPanelActions().length > 0;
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
        const channel = this.thread.channel;
        return (
            !channel?.parent_channel_id &&
            this.thread.is_editable &&
            ["channel", "group"].includes(channel?.channel_type) &&
            channel.canSelfEditInfo
        );
    }

    /** Whether an extra line is shown below the thread name in the header. */
    get hasHeaderSubline() {
        return this.showsChatLocalDateTime;
    }

    get threadNameAttClass() {
        return {
            "o-mail-DiscussContent-threadNameBox fw-bold py-0": true,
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

    async renameThread(name) {
        await this.thread.channel.rename(name);
    }

    async updateThreadDescription(description) {
        const newDescription = description.trim();
        if (!newDescription && !this.thread.channel.description) {
            return;
        }
        if (newDescription !== this.thread.channel.description) {
            await this.thread.channel.notifyDescriptionToServer(newDescription);
        }
    }
}
