import { fields } from "@mail/model/misc";
import { Record } from "@mail/model/record";
import { LIST_LOADER_STATUS } from "@mail/utils/common/list_loader";

export class MessagingMenuUIState extends Record {
    setup() {
        super.setup(...arguments);
        this.onChange(
            function computeActiveTab() {
                const activeTab = this.activeTab?.canBeShown
                    ? this.activeTab
                    : this.store.messagingMenu?.sortedVisibleTabs[0];
                // The field too: another flow can write a tab this gives back unchanged.
                return [activeTab, this.activeTab];
            },
            (activeTab) => (this.activeTab = activeTab),
            { immediate: true }
        );
        this.onChange(
            () => [this.activeTab],
            function onChangeActiveTab(activeTab) {
                // No tab to show while the menu is still being filled up.
                this.selectedFilter = activeTab?.defaultFilter;
                this.pluginFilters = {};
                this.searchTerm = "";
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.initialLoadKey],
            function onChangeInitialLoadKey(initialLoadKey) {
                if (initialLoadKey) {
                    this._ensureTabOrFilterInitialLoad();
                }
            },
            { immediate: true }
        );
    }

    static id = "id";

    activeTab = fields.One("MessagingMenuTab");
    /**
     * The active chip filter (e.g. "Unread"), if any: rendered as a filter chip, sourced
     * from `tab.filters`.
     *
     * @type {?import("models").MessagingMenuTabFilter}
     */
    selectedFilter;
    /**
     * Extra filters set by addons, keyed by an arbitrary string each addon picks for
     * itself (e.g. `"ai.agent_scope"`). ANDed with the chip filter. Display is up to
     * the addon.
     *
     * @type {Object<string, import("models").MessagingMenuTabFilter>}
     */
    pluginFilters = fields.Attr({}, { asProxy: true });
    /** @type {string} */
    id;
    searchTerm = "";
    /** Currently active plugin filters, as an array. */
    get activePluginFilters() {
        return Object.values(this.pluginFilters).filter(Boolean);
    }

    /**
     * The part of the active tab its list shows.
     *
     * @returns {import("@mail/core/public_web/messaging_menu/messaging_menu_tab_model").MessagingMenuTabDomain}
     */
    getTabDomain() {
        return {
            filters: [this.selectedFilter, ...this.activePluginFilters].filter(Boolean),
            searchTerm: this.searchTerm,
        };
    }

    get initialLoadKey() {
        if (!this._isReadyForInitialLoad() || !this.activeTab) {
            return null;
        }
        const filterKey = this.activeTab._filterKey(this.selectedFilter, this.activePluginFilters);
        return `${this.activeTab.id}__${filterKey}`;
    }

    /**
     * Set or clear (pass `undefined` as the filter) the plugin filter under `key`. Meant
     * for addon code with its own UI that needs to narrow a tab's content, keeping the
     * chip filter.
     *
     * @param {string} key
     * @param {?import("models").MessagingMenuTabFilter} filter
     */
    setPluginFilter(key, filter) {
        if (filter) {
            this.pluginFilters[key] = filter;
        } else {
            delete this.pluginFilters[key];
        }
    }

    /**
     * Handles an explicit tab selection by the user.
     *
     * Unlike setting `activeTab` programmatically, selecting a tab changes the selected
     * thread: the discuss sidebar re-opens the last conversation of the tab, or clears the
     * thread. This is separate from the `activeTab` observer to avoid clearing threads
     * during programmatic thread-to-tab synchronization.
     *
     * @param {import("models").MessagingMenuTab} tab
     * @param {Object} [options]
     * @param {boolean} [options.keepThread] Whether the selected thread stays unchanged.
     */
    selectTab(tab) {
        this.activeTab = tab;
    }

    /**
     * Whether this state may perform its initial content load. Overridden for the discuss
     * sidebar, which must wait until the thread has been restored from the URL so that
     * `activeTab` has settled on its final value before loading.
     */
    _isReadyForInitialLoad() {
        return true;
    }

    _ensureTabOrFilterInitialLoad() {
        if (
            this.activeTab.getLoadStatus(this.selectedFilter, this.activePluginFilters) ===
            LIST_LOADER_STATUS.NEW
        ) {
            this.activeTab.loadMore({
                filter: this.selectedFilter,
                pluginFilters: this.activePluginFilters,
            });
        }
    }
}
MessagingMenuUIState.register();
