import { fields, Record } from "@mail/model/export";
import { LIST_LOADER_EPOCH, LIST_LOADER_STATUS, ListLoader } from "@mail/utils/common/list_loader";
import { compareDatetime } from "@mail/utils/common/misc";

import { _t } from "@web/core/l10n/translation";

/**
 * @typedef {import("models").MessagingMenuTabFilter} MessagingMenuTabFilter
 *
 * The channels of a tab are ordered by the comparator of the active filter, falling back to the
 * one of the tab, then to the default order of the messaging menu.
 */

/**
 * Part of the content of a tab: the records matching all of `filters`, resolved server side from
 * the filter ids like the tab itself. With a search term, only `searchResults`: the records the
 * list shows for it, as the search matches what the list displays, which the server does not know.
 *
 * @typedef {{ filters: MessagingMenuTabFilter[], searchTerm?: string, searchResults?: import("models").Record[] }} MessagingMenuTabDomain
 */

/**
 * A button shown next to the search bar. An action carrying `subActions` is rendered as a
 * dropdown offering them instead: clicking it only opens the menu, so such an action has no
 * `onClick` of its own.
 *
 * @typedef {{
 *   id: string,
 *   text: string,
 *   icon?: string,
 *   iconClass?: string,
 *   isDisabled?: () => boolean,
 *   onClick?: () => void,
 *   preventDropdownClose?: boolean,
 *   subActions?: MessagingMenuTabAction[],
 * }} MessagingMenuTabAction
 */

/**
 * Defines a messaging menu tab with:
 * - `actions`: buttons shown near the search bar
 * - `filters`: chip options to narrow the content, rendered next to the search bar
 * - content: tab records loaded lazily through `counter`/`loadMore` (see `ListLoader`)
 *
 * Content can also be narrowed by any number of plugin filters (`pluginFilters`), that
 * can be provided by any addon under its own key (`setPluginFilter`). Display is up to
 * the addon. Every active plugin filter and the chip filter is ANDed together and goes
 * through the same `loadMore` flow.
 *
 * Content is always filtered server-side using the tab `id` in `MessagingMenuController`.
 *
 * To configure a tab:
 * - Add its `id` to `_get_menu_tab_domain` to define which records it contains.
 * - Add `(tab id, filter id)` to `_get_menu_tab_filter_domain` to define filter (chip or
 *   plugin) results.
 * - Add its `id` to `_get_menu_tab_priority_domain` to load specific records first.
 *
 * Tabs or filters without matching server-side cases raise a `BadRequest.
 */
export class MessagingMenuTab extends Record {
    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.store.messagingMenu?.initializeCountersFetcher],
            function onChangeInitializeCountersFetcher(initializeCountersFetcher) {
                if (
                    !initializeCountersFetcher ||
                    initializeCountersFetcher.status === "not_fetched"
                ) {
                    return;
                }
                // Dynamic tab missed `initializeCountersFetcher`, catch-up now.
                this.fetchCounter();
            },
            { immediate: true }
        );
    }

    static id = "id";
    static LOAD_MORE_LIMIT = 20;

    /**
     * Actions available next to the search bar.
     *
     * @type {MessagingMenuTabAction[]}
     */
    actions = [];
    /** @type {?string} */
    activeIcon;
    counter = this.computed(() => this._computeCounter());

    /**
     * Determines if a message should be included in this tab. Centralizes membership
     * logic to avoid scattering it across tab definitions and message model patches. The
     * server-side equivalent is resolved from `id` python side (see
     * `MessagingMenuController._get_menu_tab_domain`).
     *
     * @type {(message: import("models").Message) => boolean}
     */
    includesMessage = () => false;
    /**
     * Drives what is displayed when a tab is empty.
     *
     * @type {{
     *  title?: TranslatedString,
     *  subtitle?: string,
     *  component?: typeof import("@odoo/owl").Component,
     *  action?: { text: string, onClick: () => void }
     * }}
     */
    emptyState = { title: _t("Nothing here yet.") };
    /** Additional counter not tracked server-side (e.g. failures, push permission request). */
    extraCounter = this.computed(() => {
        if (!this.eq(this.store.messagingMenu?.odooBotNotificationsTab)) {
            return 0;
        }
        return (
            (this.store.showPushPermissionRequest ? 1 : 0) +
            this.store.failures.reduce((acc, failure) => acc + failure.notifications.length, 0)
        );
    });
    /**
     * Filters shown as buttons next to the search bar. Selecting a filter narrows the
     * displayed records (client-side via `includesMessage`/`includesChannel`). Its
     * server-side domain equivalent is resolved from `_get_menu_tab_filter_domain`.
     *
     * A filter marked `isDefault` is selected when the tab is opened, and drives the
     * tab's counter badge server-side.
     *
     * @type {MessagingMenuTabFilter[]}
     */
    filters = [];
    /**
     * Whether this tab is part of the app wide messaging menu: listed in the messaging
     * menu dropdown/discuss sidebar and counted in `globalCounter`. `false` for a tab
     * scoped to a specific context (displayed through its own dedicated UI). Context
     * specific tabs still benefit from lazy-load and counter.
     */
    appWide = true;
    /** Hide the tab from the devtools if really bothered. */
    hidden = this.localStorage(false);
    hideWhenZeroCounter = false;
    /**
     * Whether this tab contains items that need the user's attention (unread messages,
     * needactions). Impacts both the badge color (red/gray) and whether the count
     * contributes to the global messaging menu counter.
     */
    important = true;
    /** @type {string} */
    icon;
    /** @type {string|undefined} extra classes for the icon */
    iconClass;
    /** @type {string} */
    id;
    /** Record IDs that were unread at init time, used to compute the `counter` field. */
    init_counter_ids = [];
    label;
    /**
     * Loaders of the records, per combination of active filters (see `_filterKey`), or
     * `"_base"` for the unfiltered view. See `getLoader`.
     *
     * @type {Map<string, ListLoader>}
     */
    loaderByFilterKey = new Map();
    /** IDs of already loaded records, used to exclude them from `loadMore` requests. */
    loadMoreExcludeIds = this.computedShallowEqual(() => this._computeLoadMoreExcludeIds());
    messages = fields.Many("mail.message", { inverse: "messagingMenuTabsAsMessages" });
    sortedMessages = this.computedShallowEqual(() =>
        [...this.messages].sort(
            (m1, m2) => compareDatetime(m2.create_date, m1.create_date) || m2.id - m1.id
        )
    );
    /** @type {"mail.message"|"discuss.channel"} */
    recordType;
    sequence = 0;

    _computeCounter() {
        // The counter reflects the counter filter (when any), so only count loaded
        // messages matching it. `init_counter_ids` is scoped to that domain.
        const counterFilter = this.counterFilter;
        const isCountable = (message) =>
            !counterFilter?.includesMessage || counterFilter.includesMessage(message);
        const countableMessages = this.messages.filter(isCountable);
        const countedIds = new Set(countableMessages.map((m) => m.id));
        const unloadedUnreadCount = this.init_counter_ids.filter((id) => {
            if (countedIds.has(id)) {
                return false;
            }
            const message = this.store["mail.message"].get(id);
            // Count a loaded message until its own compute links it to this tab.
            return !message || (this.includesMessage(message) && isCountable(message));
        }).length;
        return countableMessages.length + unloadedUnreadCount + this.extraCounter;
    }

    _computeLoadMoreExcludeIds() {
        return this.messages.map((m) => m.id);
    }

    /** Whether `hidden`/`hideWhenZeroCounter` allow this tab to be shown. */
    get canBeShown() {
        return !this.hidden && (!this.hideWhenZeroCounter || this.counter > 0);
    }

    /** The filter the counter of this tab reflects, if any. */
    get counterFilter() {
        return this.defaultFilter;
    }

    /** Fetch the counter of this tab alone. */
    fetchCounter() {
        this.store.fetchStoreData("/mail/messaging_menu/initialize_counters", {
            filter_id_by_tab_id_by_record_type: {
                [this.recordType]: { [this.id]: this.counterFilter?.id ?? null },
            },
        });
    }

    /**
     * Whether the content of this tab, or only its part in `domain`, has a read state that
     * `markAllAsRead` clears.
     *
     * @param {MessagingMenuTabDomain} [domain]
     */
    canMarkAllAsRead(domain) {
        return !domain && this.eq(this.store.messagingMenu.notificationTab);
    }

    /** The filter selected by default when this tab is opened, if any. */
    get defaultFilter() {
        return this.filters.find((f) => f.isDefault);
    }

    /**
     * The part of this tab its counter counts: narrowed by its counter filter, if any.
     *
     * @returns {MessagingMenuTabDomain}
     */
    getCounterDomain() {
        return { filters: this.counterFilter ? [this.counterFilter] : [] };
    }

    /**
     * Whether the part of this tab in `_domain` has something to mark as read, as far as what
     * is loaded tells.
     *
     * @param {MessagingMenuTabDomain} _domain
     */
    hasUnread(_domain) {
        return this.counter > 0;
    }

    /**
     * Marks what the counter of this tab counts as read, or only the part of this tab in
     * `_domain`, whether it is loaded or not.
     *
     * @param {MessagingMenuTabDomain} [_domain]
     */
    async markAllAsRead(_domain) {
        return this.store.markNeedactionMessagesAsRead();
    }

    /** Filters in the order they are shown, right after the "All" one. */
    sortedFilters = this.computedShallowEqual(() =>
        [...this.filters].sort((f1, f2) => (f1.sequence ?? 0) - (f2.sequence ?? 0))
    );

    /**
     * Sorted ids of a given combination of active filters: the chip filter, if any and every
     * currently active plugin filter.
     *
     * @param {MessagingMenuTabFilter} [filter] The active chip filter, if any.
     * @param {MessagingMenuTabFilter[]} [pluginFilters=[]] The active plugin filters.
     * @returns {string[]}
     */
    _filterIds(filter, pluginFilters = []) {
        return [filter?.id, ...pluginFilters.map((f) => f.id)].filter(Boolean).sort();
    }

    /**
     * Deterministic key for a given combination of active filters (see `_filterIds`).
     *
     * @param {MessagingMenuTabFilter} [filter] The active chip filter, if any.
     * @param {MessagingMenuTabFilter[]} [pluginFilters=[]] The active plugin filters.
     * @returns {string}
     */
    _filterKey(filter, pluginFilters = []) {
        const ids = this._filterIds(filter, pluginFilters);
        return ids.length ? ids.join("__") : "_base";
    }

    /**
     * @param {MessagingMenuTabFilter} [filter] The active chip filter, if any.
     * @param {MessagingMenuTabFilter[]} [pluginFilters=[]] The active plugin filters.
     * @returns {import("@mail/utils/common/list_loader").ListLoaderStatus}
     */
    getLoadStatus(filter, pluginFilters = []) {
        const baseStatus = this.getLoader().getStatus(LIST_LOADER_EPOCH.OLDER);
        if (baseStatus === LIST_LOADER_STATUS.LOADED) {
            return baseStatus;
        }
        return this.getLoader(filter, pluginFilters).getStatus(LIST_LOADER_EPOCH.OLDER);
    }

    /**
     * Loader of the records matching the given active filters, of all records without any.
     *
     * @param {MessagingMenuTabFilter} [filter] The active chip filter, if any.
     * @param {MessagingMenuTabFilter[]} [pluginFilters=[]] The active plugin filters.
     * @returns {ListLoader}
     */
    getLoader(filter, pluginFilters = []) {
        const filterKey = this._filterKey(filter, pluginFilters);
        if (!this.loaderByFilterKey.has(filterKey)) {
            const filterIds = this._filterIds(filter, pluginFilters);
            this.loaderByFilterKey.set(filterKey, this._makeLoader(filterIds));
        }
        return this.loaderByFilterKey.get(filterKey);
    }

    /**
     * Fetch the next page of records for this tab, optionally scoped to a chip filter, any
     * number of plugin filters, and/or a search term. All active filters are ANDed together
     * server-side (see `MessagingMenuController._get_menu_tab_full_domain`).
     *
     * @param {object} [options]
     * @param {MessagingMenuTabFilter} [options.filter]
     * @param {MessagingMenuTabFilter[]} [options.pluginFilters]
     * @param {string} [options.searchTerm]
     */
    async loadMore({ filter, pluginFilters = [], searchTerm } = {}) {
        if (this.getLoadStatus(filter, pluginFilters) === LIST_LOADER_STATUS.LOADED) {
            return;
        }
        if (searchTerm) {
            // Search results are fetched apart from the loader: they don't affect its status.
            await this._fetchPage(this._filterIds(filter, pluginFilters), {
                exclude_ids: this.loadMoreExcludeIds,
                limit: MessagingMenuTab.LOAD_MORE_LIMIT,
                search_term: searchTerm,
            });
            return;
        }
        await this.getLoader(filter, pluginFilters).load(LIST_LOADER_EPOCH.OLDER);
    }

    /**
     * @param {string[]} filterIds see `_filterIds`
     * @param {Object} params see `MessagingMenuController.load_more`
     * @returns {Promise<import("models").Message[]|import("models").DiscussChannel[]>}
     */
    async _fetchPage(filterIds, params) {
        const result = await this.store.fetchStoreData(
            `/mail/messaging_menu/${this.recordType}/load_more`,
            { tab_id: this.id, filter_ids: filterIds, ...params },
            { requestData: true }
        );
        return this.recordType === "mail.message" ? result.messages : result.channels;
    }

    /** @param {string[]} filterIds see `_filterIds` */
    _makeLoader(filterIds) {
        return new ListLoader({
            fetch: (params) => this._fetchPage(filterIds, params),
            getKnownIds: () => this.loadMoreExcludeIds,
            limit: MessagingMenuTab.LOAD_MORE_LIMIT,
        });
    }
}

MessagingMenuTab.register();
