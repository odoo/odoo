import { ActionList } from "@mail/core/common/action_list";
import { GroupedPanel, isGroupedSubPanel, usesGroupedPanel } from "@mail/core/common/grouped_panel";
import { Composer } from "@mail/core/common/composer";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { Thread } from "@mail/core/common/thread";
import { AutoresizeInput } from "@mail/core/common/autoresize_input";
import { CountryFlag } from "@mail/core/common/country_flag";
import { MessageHighlightPlugin } from "@mail/core/common/message_highlight_plugin";
import { RenameThreadPlugin } from "@mail/core/common/rename_thread_plugin";
import { useThreadActions } from "@mail/core/common/thread_actions";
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

export class ChatWindow extends Component {
    static components = {
        ActionList,
        GroupedPanel,
        CountryFlag,
        DiscussAvatar,
        Dropdown,
        Thread,
        Composer,
        AutoresizeInput,
        Typing,
    };
    static template = "mail.ChatWindow";

    actionsMenuButtonRef = signal.ref();
    parentChannelRef = signal.ref();
    needactionCounterRef = signal.ref();
    composerHiddenContainerRef = signal.ref();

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
            // The panels are tabs of one panel, opened by the "Details" entry.
            const groups = partition.group
                .map((actions) => actions.filter((action) => !this.isInGroupedPanel(action)))
                .filter((actions) => actions.length);
            return [quickInDropdown, partition.other, ...groups];
        });
        this.groupedPanelTabs = computed(() =>
            this.threadActions.partition.group
                .flat()
                .filter((action) => this.isInGroupedPanel(action))
        );
        this.actionsMenuButtonHover = useHover(this.actionsMenuButtonRef);
        this.parentChannelHover = useHover(this.parentChannelRef);
        this.isMobileOS = isMobileOS();
        this.channelDisplayName = computed(() => this.props.chatWindow.channel?.displayName);
        useBackButton(() => this.close());
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent() {}

    /** Whether the panel of the action is shown as the details or one of their sections. */
    usesGroupedPanel(action) {
        return usesGroupedPanel(action, this.threadActions);
    }

    /** Whether the panel of the action is a section of the details, @see ConversationDetails */
    isInGroupedPanel(action) {
        return isGroupedSubPanel(action, this.threadActions);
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
            "mb-2": !this.ui.isSmall(),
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

    get style() {
        const textDirection = localization.direction;
        const offsetFrom = textDirection === "rtl" ? "left" : "right";
        const visibleOffset = this.ui.isSmall() ? 0 : this.props.right;
        const oppositeFrom = offsetFrom === "right" ? "left" : "right";
        return `${offsetFrom}: ${visibleOffset}px; ${oppositeFrom}: auto;`;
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
