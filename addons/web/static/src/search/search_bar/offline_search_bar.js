import { useAutofocus, useBus, useService } from "@web/core/utils/hooks";
import { Component, computed, onWillStart, usePlugin, proxy, signal, t, useProps } from "@odoo/owl";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { fuzzyLookup } from "@web/core/utils/search";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { useCommand } from "@web/core/commands/command_hook";
import { _t } from "@web/core/l10n/translation";

const INITIAL_SEARCH_LIMIT = 8;

export class OfflineSearchBar extends Component {
    static template = "web.OfflineSearchBar";
    static components = {
        Dropdown,
        DropdownItem,
    };
    props = useProps({
        autofocus: t.boolean().optional(),
        toggler: t.object().optional(),
    });

    rootRef = signal.ref();
    autofocusRef = signal.ref();

    setup() {
        this.ui = useService("ui");
        this.inputRef = this.autofocusRef;
        this.visibilityState = proxy(this.props.toggler?.state || { showSearchBar: true });
        if (!(this.env.config.disableSearchBarAutofocus || !this.props.autofocus)) {
            // only force the focus on touch devices on small screens, and there only
            // once the user opened the search bar with the toggler: focusing it when
            // it is displayed by default would open the virtual keyboard
            const waitForToggle = this.props.toggler && this.ui.isSmall;
            useAutofocus({
                ref: waitForToggle
                    ? computed(() =>
                          this.visibilityState.manuallyToggled ? this.inputRef() : null
                      )
                    : this.inputRef,
                mobile: this.ui.isSmall,
            });
        }
        this.searchBarDropdownState = useDropdownState();
        useCommand(
            _t("Toggle search panel"),
            () => {
                if (this.searchBarDropdownState.isOpen) {
                    this.searchBarDropdownState.close();
                } else if (!this.isSearchMenuDisabled) {
                    this.searchBarDropdownState.open();
                }
            },
            {
                hotkey: "alt+shift+q",
                hotkeyOptions: { bypassEditableProtection: true },
            }
        );

        useHotkey("backspace", () => this.onBackspace(), {
            area: () => this.inputRef(),
            bypassEditableProtection: true,
            isAvailable: () => this.inputRef()?.value === "",
        });

        this.allSearches = [];
        this.state = proxy({
            searches: [],
            limit: INITIAL_SEARCH_LIMIT,
        });

        this.currentSearch = computed(() => {
            const currentSearch = this.env.searchModel.getCurrentSearch();
            return (
                this.allSearches.find((search) => search.key === currentSearch.key) || currentSearch
            );
        });
        useBus(this.env.searchModel, "update", () => signal.trigger(this.currentSearch));

        const offlinePlugin = usePlugin(OfflinePlugin);
        onWillStart(async () => {
            const { actionId, viewType } = this.env.config;
            this.allSearches = await offlinePlugin.getAvailableSearches(actionId, viewType);
            this.emptySearch = this.allSearches.find((search) => !search.facets.length) || null;
            this.state.searches = this.allSearches;
        });
    }

    get isSearchMenuDisabled() {
        return (
            this.allSearches.length === 0 || (this.allSearches.length === 1 && !!this.emptySearch)
        );
    }

    canRemoveSearch() {
        const currentSearch = this.currentSearch();
        return (
            currentSearch.facets.length &&
            (this.emptySearch ||
                (this.allSearches.length && currentSearch.key !== this.allSearches[0].key))
        );
    }

    selectSearch(search) {
        this.state.value = search.key;
        this.env.searchModel.applySearch(search);
    }

    onBackspace() {
        if (this.emptySearch && this.inputRef()?.value === "") {
            this.selectSearch(this.emptySearch);
        }
    }

    onRemoveSearch() {
        this.selectSearch(this.emptySearch || this.allSearches[0]);
    }

    /**
     * The input can be too narrow to be tapped on small screens, so the blank
     * area around it acts as the input.
     *
     * @param {PointerEvent} ev
     */
    onSearchBoxClick(ev) {
        if (!ev.target.closest(".o_searchview_facet")) {
            this.inputRef().focus();
        }
    }

    onSearchInput(ev) {
        const query = ev.target.value;
        if (!query) {
            this.state.searches = this.allSearches;
        } else {
            this.state.searches = fuzzyLookup(query, this.allSearches, ({ facets }) =>
                facets.map((f) => (f.type === "field" ? f.title : "") + f.values.join("")).join("")
            );
        }
        if (!this.state.searches.length) {
            this.searchBarDropdownState.close();
        } else {
            this.searchBarDropdownState.open();
        }
    }

    onSelect(search) {
        const el = this.inputRef();
        if (el) {
            el.value = "";
        }
        this.selectSearch(search);
    }

    onShowMoreSearches() {
        this.state.limit += INITIAL_SEARCH_LIMIT;
    }
}
