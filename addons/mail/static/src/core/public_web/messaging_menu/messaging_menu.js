import { DateSection } from "@mail/core/common/date_section";
import { DiscussSearch } from "@mail/core/public_web/discuss_search";
import { IsolatedDropdown } from "@mail/core/public_web/messaging_menu/isolated_dropdown";
import { MessageInCard } from "@mail/core/public_web/messaging_menu/message_in_card";
import { MessageInDialog } from "@mail/core/public_web/messaging_menu/message_in_dialog";
import { MessagingMenuEmpty } from "@mail/core/public_web/messaging_menu/messaging_menu_empty";
import { MessagingMenuItem } from "@mail/core/public_web/messaging_menu/messaging_menu_item";
import { NotificationItem } from "@mail/core/public_web/notification_item";
import { htmlToTextContentInline } from "@mail/utils/common/format";
import { useSearch, useVisible } from "@mail/utils/common/hooks";
import { incrementFn } from "@mail/utils/common/signal";

import { Component, computed, signal, types, useEffect, useProps } from "@odoo/owl";

import { hasTouch, isDisplayStandalone, isIOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { useService } from "@web/core/utils/hooks";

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
    filteredMessages = computed(() => {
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
            return this.messageSearch.results;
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
    loadMoreRef = signal.ref();

    setup() {
        super.setup();
        this.dialog = useService("dialog");
        this.notification = useService("mail.notification.permission");
        this.messageSearch = useSearch({
            fetch: (term) =>
                this.activeTab().loadMore({
                    filter: this.state().selectedFilter,
                    pluginFilters: this.state().activePluginFilters,
                    searchTerm: term,
                }),
            filter: (term) =>
                this.filteredMessages().filter((m) => {
                    const normalizedTerms = normalize(term);
                    return (
                        normalize(m.thread?.displayName).includes(normalizedTerms) ||
                        normalize(m.authorName).includes(normalizedTerms) ||
                        normalize(htmlToTextContentInline(m.bodyPreview || "")).includes(
                            normalizedTerms
                        ) ||
                        normalize(htmlToTextContentInline(m.body || "")).includes(normalizedTerms)
                    );
                }),
            deps: () => [this.filteredMessages()],
        });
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
            this.messageSearch.searchTerm = this.state().searchTerm;
        });
        this.hasTouch = hasTouch;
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

    /** @param {import("@mail/core/public_web/messaging_menu/messaging_menu_tab_model").MessagingMenuTabAction} action */
    onClickAction(action) {
        action.onClick();
        if (!action.preventDropdownClose) {
            this.close?.();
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
        this.close?.();
    }
}
