import { ActionList } from "@mail/core/common/action_list";
import { DateSection } from "@mail/core/common/date_section";
import { DiscussSearch } from "@mail/core/public_web/discuss_search";
import { IsolatedDropdown } from "@mail/core/public_web/messaging_menu/isolated_dropdown";
import { MessageInCard } from "@mail/core/public_web/messaging_menu/message_in_card";
import { MessageInDialog } from "@mail/core/public_web/messaging_menu/message_in_dialog";
import { MessagingMenuEmpty } from "@mail/core/public_web/messaging_menu/messaging_menu_empty";
import { MessagingMenuItem } from "@mail/core/public_web/messaging_menu/messaging_menu_item";
import { useMessagingMenuTabActions } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_actions";
import { MessagingMenuTabContextMenu } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_context_menu";
import { NotificationItem } from "@mail/core/public_web/notification_item";
import { htmlToTextContentInline } from "@mail/utils/common/format";
import {
    onClickIntent,
    propComputed,
    propStatic,
    usePropsPlus,
    useRightClickMenu,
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
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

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
        ActionList,
        DateSection,
        DiscussSearch,
        IsolatedDropdown,
        MessageInCard,
        MessagingMenuItem,
        MessagingMenuEmpty,
        MessagingMenuTabContextMenu,
        NotificationItem,
    };
    static template = "mail.MessagingMenu";

    isIosPwa = isIOS() && isDisplayStandalone();
    isCollapsible = computed(
        () => this.ancestors.inDiscussApp && !this.ui.isSmall() && !this.props.cards
    );
    /** @type {import("@odoo/owl").Signal<import("models").MessagingMenuTab|undefined>} */
    rightClickedTab = signal(undefined);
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
        this.dialog = usePlugin(DialogPlugin);
        this.notification = useService("mail.notification.permission");
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        this.props = usePropsPlus({
            cards: propStatic(types.boolean().optional(false)),
            close: propStatic(types.function().optional()),
            /** In the folded discuss sidebar: only the tabs show. */
            folded: propComputed(types.boolean().optional(false)),
            onToggleSidebar: propStatic(types.function().optional()),
            searchInputAutofocus: propStatic(
                types.signal(types.number()).optional(() => signal(0))
            ),
            selectedState: propStatic(
                types.signal(types.instanceOf(this.store.MessagingMenuUIState))
            ),
        });
        this.state = this.props.selectedState;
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
        this.messageSearch = usePlugin(SearchStatePlugin);
        this.focusSearchInput = incrementFn(this.props.searchInputAutofocus);
        // Bound once so `onClickMessage` is a stable (static prop) handler.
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
            const isMessageTab = this.state().activeTab.recordType === "mail.message";
            this.messageSearch.searchTerm.set(isMessageTab ? this.state().searchTerm : "");
        });
        this.hasTouch = hasTouch;
        onClickIntent(this.navRef, (ev) => {
            const tab = this.getTabOfEvent(ev);
            if (tab?.getLoadStatus(tab.defaultFilter) === "new") {
                tab.loadMore({ filter: tab.defaultFilter });
            }
        });
        useReorderSlide(this.tabContentRef, () => this.rowKeys());
        this.tabActions = useMessagingMenuTabActions({ tab: this.rightClickedTab });
        this.listActions = useMessagingMenuTabActions({
            tab: this.activeTab,
            domain: () => this.getListDomain(),
        });
        this.tabContextMenu = useRightClickMenu(this.navRef, {
            extraMenuProps: () => ({ actionsList: this.tabActions.actionsComputed }),
            onContextMenu: (ev) => this.onContextMenuNav(ev),
        });
    }

    /** Keys of the rows of the list, in their order. */
    rowKeys() {
        return this.messages().map((m) => m.localId);
    }

    get isEmpty() {
        return !this.messages().length && !this.showPushPermissionRequest;
    }

    /** Whether the next page loads once the end of the list is visible, the previous one listed. */
    get canLoadMore() {
        const loadStatus = this.activeTab().getLoadStatus(
            this.state().selectedFilter,
            this.state().activePluginFilters
        );
        return !this.state().searchTerm && loadStatus === "idle";
    }

    get visibleTabs() {
        return this.store.messagingMenu.sortedVisibleTabs;
    }

    /**
     * Name of a group of failed notifications: patches handle their own notification
     * types and call `super` for the other ones.
     *
     * @param {import("models").Failure} failure
     */
    getFailureNotificationName(failure) {
        return _t("Failure: %(modelName)s", { modelName: failure.modelName });
    }

    /**
     * @param {Event} ev
     * @returns {import("models").MessagingMenuTab|undefined}
     */
    getTabOfEvent(ev) {
        const tabId = ev.target.closest?.(".o-mail-MessagingMenu-tab")?.dataset.id;
        return this.visibleTabs.find((t) => String(t.id) === tabId);
    }

    /**
     * The part of the active tab its list shows.
     *
     * @returns {import("@mail/core/public_web/messaging_menu/messaging_menu_tab_model").MessagingMenuTabDomain}
     */
    getListDomain() {
        return this.state().getTabDomain();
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

    /**
     * In the discuss sidebar, the tabs toggle it: a tab expands it on its list, without closing
     * the conversation if one is open, and the active tab collapses it.
     *
     * @param {import("models").MessagingMenuTab} tab
     */
    onClickTab(tab) {
        if (this.props.folded()) {
            if (this.store.discuss.thread) {
                this.state().activeTab = tab;
            } else {
                this.state().selectTab(tab);
            }
            this.props.onToggleSidebar();
        } else if (
            this.isCollapsible() &&
            this.store.discuss.canCollapseSidebar() &&
            tab.eq(this.activeTab())
        ) {
            this.props.onToggleSidebar();
        } else {
            this.state().selectTab(tab);
        }
    }

    /** @param {MouseEvent} ev */
    onContextMenuNav(ev) {
        const tab = this.getTabOfEvent(ev);
        this.rightClickedTab.set(tab);
        if (this.tabActions.actions.length) {
            this.tabContextMenu.open(ev, tab);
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

    /**
     * Opens the records of a group of failed notifications: patches handle their own
     * notification types and call `super` for the other ones.
     *
     * @param {import("models").Failure} _failure
     * @param {Object} [_options]
     * @param {boolean} [_options.isMiddleClick]
     */
    openFailureView(_failure, _options) {}
}
