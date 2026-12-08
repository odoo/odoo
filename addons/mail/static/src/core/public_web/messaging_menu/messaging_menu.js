import { DateSection } from "@mail/core/common/date_section";
import { DiscussSearch } from "@mail/core/public_web/discuss_search";
import { IsolatedDropdown } from "@mail/core/public_web/messaging_menu/isolated_dropdown";
import { MessageInCard } from "@mail/core/public_web/messaging_menu/message_in_card";
import { MessageInDialog } from "@mail/core/public_web/messaging_menu/message_in_dialog";
import { MessagingMenuEmpty } from "@mail/core/public_web/messaging_menu/messaging_menu_empty";
import { MessagingMenuItem } from "@mail/core/public_web/messaging_menu/messaging_menu_item";
import { NotificationItem } from "@mail/core/public_web/notification_item";
import { htmlToTextContentInline } from "@mail/utils/common/format";
import {
    onClickIntent,
    propStatic,
    usePeek,
    usePropsPlus,
    useVisible,
} from "@mail/utils/common/hooks";
import { SearchStatePlugin } from "@mail/utils/common/search_state_plugin";
import { computedShallowEqual, incrementFn } from "@mail/utils/common/signal";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import {
    Component,
    computed,
    onMounted,
    onPatched,
    onWillPatch,
    providePlugins,
    signal,
    types,
    useEffect,
    usePlugin,
} from "@odoo/owl";

import { hasTouch, isDisplayStandalone, isIOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";

/** How long the pointer rests on a tab for the shown list to change to it. */
export const PEEK_TAB_DELAY = 50;
/** How long a re-ordered row stays in place before it slides, so it does not leave at the first key. */
const REORDER_DELAY = 300;
/** How long a re-ordered row takes to slide to its new place. */
const REORDER_DURATION = 200;

/**
 * Slides the rows of the list from their previous place when they only change order.
 *
 * @param {import("@odoo/owl").Signal<HTMLElement|null>} listRef
 * @param {() => string[]} keys keys of the rows, in their order
 */
function useReorderSlide(listRef, keys) {
    let previousKeys = [];
    /** @type {Map<HTMLElement, number>|undefined} */
    let previousTops;
    /** @type {WeakMap<HTMLElement, Animation>} */
    const slides = new WeakMap();
    const rows = () => [
        ...(listRef()?.querySelectorAll(":scope > .o-mail-MessagingMenuItem") ?? []),
    ];
    onMounted(() => (previousKeys = keys()));
    onWillPatch(() => {
        const nextKeys = keys();
        const known = new Set(previousKeys);
        const reordered =
            nextKeys.length === previousKeys.length &&
            nextKeys.every((key) => known.has(key)) &&
            nextKeys.some((key, i) => key !== previousKeys[i]);
        previousKeys = nextKeys;
        previousTops = reordered
            ? new Map(rows().map((el) => [el, el.getBoundingClientRect().top]))
            : undefined;
    });
    onPatched(() => {
        if (!previousTops) {
            return;
        }
        for (const el of rows()) {
            slides.get(el)?.cancel();
            const offset = previousTops.get(el) - el.getBoundingClientRect().top;
            if (!offset) {
                continue;
            }
            slides.set(
                el,
                el.animate([{ transform: `translateY(${offset}px)` }, { transform: "none" }], {
                    delay: REORDER_DELAY,
                    duration: REORDER_DURATION,
                    easing: "cubic-bezier(0.2, 0, 0, 1)",
                    fill: "backwards",
                })
            );
        }
        previousTops = undefined;
    });
}

export class MessagingMenu extends Component {
    static components = {
        DateSection,
        DiscussSearch,
        IsolatedDropdown,
        MessageInCard,
        MessagingMenuItem,
        MessagingMenuEmpty,
        NotificationItem,
    };
    static template = "mail.MessagingMenu";

    isIosPwa = isIOS() && isDisplayStandalone();
    isCollapsible = computed(() => this.ancestors.inDiscussApp && !this.ui.isSmall());
    /** Whether the list is hidden in the discuss sidebar, so that it shows over the content. */
    canPeek = computed(() => this.isCollapsible() && this.store.discuss.isSidebarCollapsed);
    /** @type {import("@odoo/owl").Signal<import("models").MessagingMenuUIState|undefined>} */
    peekedTabState = signal(undefined);
    /** The tab shown as active: the peeked one only has the look of a hovered tab. */
    selectedTab = computed(() => this.props.selectedState().activeTab);
    containerRef = signal.ref();
    filteredMessages = computedShallowEqual(() => {
        const filters = [...this.state().activePluginFilters];
        if (this.state().selectedFilter) {
            filters.push(this.state().selectedFilter);
        }
        const messages = this.activeTab().sortedMessages;
        return messages.filter((m) =>
            filters.every((f) => !f.includesMessage || f.includesMessage(m))
        );
    });
    messages = computed(() => {
        if (this.state().searchTerm) {
            return this.messageSearch.results();
        }
        return this.filteredMessages();
    });
    messagesByDay = computed(() => {
        const messages = [...this.messages()].sort(
            (m1, m2) => m2.datetime.toMillis() - m1.datetime.toMillis() || m2.id - m1.id
        );
        return Map.groupBy(messages, (message) => message.dateDay);
    });
    tabContentRef = signal.ref();
    navRef = signal.ref();
    loadMoreRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.dialog = useService("dialog");
        this.notification = useService("mail.notification.permission");
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        this.props = usePropsPlus({
            close: propStatic(types.function().optional()),
            onToggleSidebar: propStatic(types.function().optional()),
            searchInputAutofocus: propStatic(
                types.signal(types.number()).optional(() => signal(0))
            ),
            selectedState: propStatic(
                types.signal(types.instanceOf(this.store.MessagingMenuUIState))
            ),
        });
        /** The state of the shown list: the one of the peeked tab, if any, also while it hides. */
        this.state = computed(
            () => (this.canPeek() && this.peekedTabState()) || this.props.selectedState()
        );
        this.activeTab = computed(() => this.state().activeTab);
        providePlugins([SearchStatePlugin], {
            fetch: (term) =>
                this.activeTab().loadMore({
                    filter: this.state().selectedFilter,
                    pluginFilters: this.state().activePluginFilters,
                    searchTerm: term,
                }),
            filter: (term) => {
                const normalizedTerm = normalize(term);
                const matches = (text) => normalize(text).includes(normalizedTerm);
                return this.filteredMessages().filter(
                    (m) =>
                        matches(m.thread?.displayName) ||
                        matches(m.authorName) ||
                        matches(htmlToTextContentInline(m.bodyPreview || "")) ||
                        matches(m.bodyTextContentInline) ||
                        m.pollOptionLabels.some(matches)
                );
            },
            deps: () => [this.filteredMessages()],
        });
<<<<<<< daffd481f8206298c60c9f7fa352e53b982f6dc8
        this.messageSearch = usePlugin(SearchStatePlugin);
        this.focusSearchInput = incrementFn(this.props.searchInputAutofocus);
        // Bound once so `onClickMessage` is a stable (static prop) handler.
||||||| 52348e18105bc9db7eb511fcdd4b4bf0aafc10e0
        this.store = useService("mail.store");
        this.state = useProps.static(
            "state",
            types.signal(types.instanceOf(this.store.MessagingMenuUIState))
        );
        this.activeTab = computed(() => this.state().activeTab);
        this.close = useProps.static("close", types.function().optional());
        this.searchInputAutofocus = useProps.static(
            "searchInputAutofocus",
            types.signal(types.number()).optional(() => signal(0))
        );
        this.focusSearchInput = incrementFn(this.searchInputAutofocus);
        this.ui = useService("ui");
        // Bound once so `onClickMessage` is a stable (useProps.static) handler.
=======
        this.store = useService("mail.store");
        this.state = useProps.static(
            "state",
            types.signal(types.instanceOf(this.store.MessagingMenuUIState))
        );
        this.activeTab = computed(() => this.state().activeTab);
        this.close = useProps.static("close", types.function().optional());
        this.searchInputAutofocus = useProps.static(
            "searchInputAutofocus",
            types.signal(types.number()).optional(() => signal(0))
        );
        this.focusSearchInput = incrementFn(this.searchInputAutofocus);
        this.cards = useProps.static("cards", types.boolean().optional(false));
        this.ui = useService("ui");
        // Bound once so `onClickMessage` is a stable (useProps.static) handler.
>>>>>>> 6c850d9780420dd2cac817f54db2d4713416b711
        this.onClickMessage = this.onClickMessage.bind(this);
        useVisible(this.loadMoreRef, (isVisible) => {
            if (isVisible) {
                this.activeTab().loadMore({
                    filter: this.state().selectedFilter,
                    pluginFilters: this.state().activePluginFilters,
                });
            }
        });
        // On search term change: update the search state.
        useEffect(() => {
            this.messageSearch.searchTerm.set(this.state().searchTerm);
        });
        this.hasTouch = hasTouch;
        // The whole sidebar of the discuss app peeks, with the handle that resizes the list.
        const peekRef = () =>
            this.containerRef()?.closest(".o-mail-DiscussApp-sidebar") ?? this.containerRef();
        this.peek = usePeek(peekRef, {
            enabled: () => this.canPeek(),
            // Only the tabs show the list, not the space around them nor the toggle.
            triggerSelector: ".o-mail-MessagingMenu-tab",
            keep: () => Boolean(this.state().searchTerm),
        });
        // Shown, the list changes once the pointer rests on a tab, not on each tab it passes.
        this.peekTabLater = useDebounced((tab) => {
            if (this.peek.isOpen()) {
                this.peekTab(tab);
            }
        }, PEEK_TAB_DELAY);
        onClickIntent(this.navRef, (ev) => {
            const tabId = ev.target.closest?.(".o-mail-MessagingMenu-tab")?.dataset.id;
            const tab = this.visibleTabs.find((t) => String(t.id) === tabId);
            if (tab?.getLoadStatus(tab.defaultFilter) === "new") {
                tab.loadMore({ filter: tab.defaultFilter });
            }
        });
        useReorderSlide(this.tabContentRef, () => this.rowKeys());
    }

    /** Keys of the rows of the list, in their order. */
    rowKeys() {
        return this.messages().map((m) => m.localId);
    }

    get isEmpty() {
        return !this.messages().length && !this.showPushPermissionRequest;
    }

    /** Whether the next page loads once the end of the list is visible. */
    get canLoadMore() {
        const loadStatus = this.activeTab().getLoadStatus(
            this.state().selectedFilter,
            this.state().activePluginFilters
        );
        return !this.state().searchTerm && ["idle", "loading"].includes(loadStatus);
    }

    get visibleTabs() {
        return this.store.messagingMenu.sortedVisibleTabs;
    }

    /** Counter shown on a tab's badge, if any. */
    getTabCounter(tab) {
        return tab.counter;
    }

    get noSearchResultText() {
        return this.state().searchTerm ? _t('No results for "%s".', this.state().searchTerm) : "";
    }

    get noFilterResultText() {
        return _t("No conversation matches this filter.");
    }

    /**
     * Whether the OdooBot extras (delivery failures, push permission request) may be
     * shown for the active tab.
     */
    get showNotificationHubExtras() {
        const menu = this.store.messagingMenu;
        return (
            !this.state().searchTerm &&
            !this.state().selectedFilter &&
            this.state().activeTab.eq(menu.odooBotNotificationsTab)
        );
    }

    get showPushPermissionRequest() {
        return this.store.showPushPermissionRequest && this.showNotificationHubExtras;
    }

    get notificationRequest() {
        return {
            body: _t("Stay tuned! Enable push notifications to never miss a message."),
            displayName: _t("Turn on notifications"),
            partner: this.store.odoobot,
        };
    }

    toggleSidebarTitle() {
        return this.store.discuss.isSidebarCollapsed
            ? _t("Expand sidebar")
            : _t("Collapse sidebar");
    }

    /**
     * Shows the list of the tab over the content, without selecting it: that would close the
     * conversation.
     *
     * @param {import("models").MessagingMenuTab} tab
     */
    peekTab(tab) {
        if (!this.canPeek()) {
            return;
        }
        if (!this.peek.isOpen()) {
            this.resetPeek();
        }
        if (tab.eq(this.selectedTab())) {
            this.clearPeekedTab();
        } else if (this.peekedTabState()) {
            this.peekedTabState().activeTab = tab;
        } else {
            this.peekedTabState.set(
                this.store.MessagingMenuUIState.insert({
                    id: `${this.props.selectedState().id}.peek`,
                    activeTab: tab,
                })
            );
        }
    }

    clearPeekedTab() {
        const peekedTabState = this.peekedTabState();
        this.peekedTabState.set(undefined);
        peekedTabState?.delete();
    }

    /**
     * Drops the tab and the search of the last peek. They stay once it ends, so that the list
     * hides as it was shown, until the next one.
     */
    resetPeek() {
        this.clearPeekedTab();
        this.props.selectedState().searchTerm = "";
    }

    onClickToggleSidebar() {
        this.peek.close();
        this.resetPeek();
        this.props.onToggleSidebar();
    }

    /**
     * Whether the tab looks selected: with the list hidden, only the one of the conversation.
     *
     * @param {import("models").MessagingMenuTab} tab
     */
    isTabSelected(tab) {
        return (
            tab.eq(this.selectedTab()) && (!this.canPeek() || Boolean(this.store.discuss.thread))
        );
    }

    /** @param {import("models").MessagingMenuTab} tab */
    onClickTab(tab) {
        if (this.canPeek()) {
            this.peekTab(tab);
            this.peek.open();
            return;
        }
        this.clearPeekedTab();
        this.props.selectedState().selectTab(tab);
    }

    /** A conversation of the list is opened in the content. */
    onOpenConversation() {
        if (!this.peek.isOpen()) {
            return;
        }
        this.props.selectedState().activeTab = this.activeTab();
        this.peek.closeOnceLeft();
    }

    /**
     * @param {FocusEvent} ev
     * @param {import("models").MessagingMenuTab} tab
     */
    onFocusTab(ev, tab) {
        if (ev.target.matches(":focus-visible")) {
            this.peekTab(tab);
        }
    }

    /**
     * @param {PointerEvent} ev
     * @param {import("models").MessagingMenuTab} tab
     */
    onPointerenterTab(ev, tab) {
        if (ev.pointerType !== "mouse") {
            return;
        }
        if (this.peek.isOpen()) {
            this.peekTabLater(tab);
        } else {
            this.peekTab(tab);
        }
    }

    /** @param {import("@mail/core/public_web/messaging_menu/messaging_menu_tab_model").MessagingMenuTabAction} action */
    onClickAction(action) {
        action.onClick();
        if (!action.preventDropdownClose) {
            this.props.close?.();
        }
    }

    /**
     * @param {import("models").Message} message
     * @param {Object} [param0]
     * @param {boolean} [param0.isMiddleClick] - Whether the click is a middle click or a ctrl+click.
     */
    onClickMessage(message, { isMiddleClick } = {}) {
        if (!message.thread) {
            this.dialog.add(MessageInDialog, { message });
            return;
        }
        if (!isMiddleClick) {
            this.onOpenConversation();
        }
        message.thread.highlightMessage = message;
        message.thread
            .open({
                focus: true,
                fromMessagingMenu: true,
                bypassCompact: true,
                newWindow: isMiddleClick,
            })
            .then?.(() => {
                if (message.needaction) {
                    message.setDone();
                }
            })
            .catch((error) => {
                if (error.exceptionName === "odoo.exceptions.AccessError") {
                    this.dialog.add(MessageInDialog, { message });
                    return;
                }
                throw error;
            });
        this.props.close?.();
    }
}
