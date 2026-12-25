import { Component, proxy, signal, useListener, useProps, t, usePlugin } from "@odoo/owl";
import { useAutofocus } from "@web/core/utils/hooks";
import { PosUiPlugin } from "@point_of_sale/app/plugins/pos_ui_plugin";

export function groupSearchesByField(searches) {
    const searchesByField = new Map();
    for (const search of searches) {
        if (!searchesByField.has(search.fieldName)) {
            searchesByField.set(search.fieldName, []);
        }
        searchesByField.get(search.fieldName).push(search);
    }
    return searchesByField;
}

/**
 * Search bar showing the applied searches as backend-like facets.
 *
 * `config.searches` is the list of applied `{ fieldName, searchTerm }`; every
 * change (add, remove, edit) calls `onSearch` with the whole new list.
 * `config.selectedFilter` is the status tab: Invoice Number is only offered on
 * the Paid tab.
 */
export class SearchBar extends Component {
    static template = "point_of_sale.SearchBar";
    props = useProps({
        config: t.object(),
        placeholder: t.string(),
        onSearch: t.function(),
    });

    autofocusRef = signal.ref();

    setup() {
        this.ui = usePlugin(PosUiPlugin);
        useAutofocus({ ref: this.autofocusRef });
        useListener(window, "click", this._hideOptions.bind(this));
        this.searchFieldsList = [...this.props.config.searchFields.keys()];
        const defaultSearchFieldId = this.searchFieldsList.indexOf(
            this.props.config.defaultSearchFieldName
        );
        this.state = proxy({
            searchInput: "",
            selectedSearchFieldId: defaultSearchFieldId == -1 ? 0 : defaultSearchFieldId,
            showSearchFields: false,
        });
    }
    getFacets() {
        const facets = [];
        for (const [fieldName, searches] of groupSearchesByField(this.props.config.searches)) {
            const values = searches.map((search) => search.searchTerm).filter(Boolean);
            if (values.length) {
                const label = this.props.config.searchFields.get(fieldName);
                facets.push({ fieldName, label, values });
            }
        }
        return facets;
    }
    focusInput() {
        this.autofocusRef()?.focus();
    }
    removeFacet(facet) {
        this.props.onSearch(
            this.props.config.searches.filter((search) => search.fieldName !== facet.fieldName)
        );
        this.focusInput();
    }
    editFacet(facet) {
        const searches = [...this.props.config.searches];
        const index = searches.findLastIndex((search) => search.fieldName === facet.fieldName);
        const [editedSearch] = searches.splice(index, 1);
        this.props.onSearch(searches);
        this.state.searchInput = editedSearch.searchTerm;
        const fieldId = this.searchFieldsList.indexOf(facet.fieldName);
        this.state.selectedSearchFieldId = fieldId == -1 ? 0 : fieldId;
        this.state.showSearchFields = true;
        this.focusInput();
    }
    /**
     * When pressing vertical arrow keys, do not move the input cursor.
     * Escape closes the suggestions first, then clears the input.
     */
    onSearchInputKeydown(event) {
        if (["ArrowUp", "ArrowDown"].includes(event.key)) {
            event.preventDefault();
        } else if (event.key === "Escape") {
            if (this.state.showSearchFields) {
                this.state.showSearchFields = false;
            } else {
                this.state.searchInput = "";
            }
        } else if (event.key === "Backspace" && !this.state.searchInput) {
            const lastFacet = this.getFacets().at(-1);
            if (lastFacet) {
                this.removeFacet(lastFacet);
            }
        }
    }
    /**
     * When vertical arrow keys are pressed, select fields for searching.
     * When enter key is pressed, trigger search event if there is searchInput.
     */
    onSearchInputKeyup(event) {
        if (["ArrowUp", "ArrowDown"].includes(event.key)) {
            this.state.selectedSearchFieldId = this._fieldIdToSelect(event.key);
        } else if (event.key === "Escape" || !this.state.searchInput) {
            // Escape with text left: keydown closed the suggestions, do not reopen them.
            this.state.showSearchFields = false;
        } else if (event.key === "Enter") {
            this._onClickSearchField(this.searchFieldsList[this.state.selectedSearchFieldId]);
        } else {
            if (this.state.selectedSearchFieldId === -1 && this.searchFieldsList.length) {
                this.state.selectedSearchFieldId = 0;
            }
            this.state.showSearchFields = true;
        }
    }
    /**
     * Called when a search field is clicked.
     */
    _onClickSearchField(fieldName) {
        this.state.showSearchFields = false;
        const searchTerm = this.state.searchInput;
        this.state.searchInput = "";
        // Typed then applied before a render (e.g. by a scanner), the input
        // would keep its text: the rendered value did not change.
        if (this.autofocusRef()) {
            this.autofocusRef().value = "";
        }
        this.focusInput();
        const searches = this.props.config.searches;
        if (
            searches.some(
                (search) => search.fieldName === fieldName && search.searchTerm === searchTerm
            )
        ) {
            return;
        }
        this.props.onSearch([...searches, { fieldName, searchTerm }]);
    }
    /**
     * Given an arrow key, return the next selectedSearchFieldId.
     * E.g. If the selectedSearchFieldId is 1 and ArrowDown is pressed, return 2.
     *
     * @param {string} key vertical arrow key
     */
    _fieldIdToSelect(key) {
        const length = this.searchFieldsList.length;
        if (!length) {
            return null;
        }
        if (this.state.selectedSearchFieldId === -1) {
            return 0;
        }
        const current = this.state.selectedSearchFieldId || length;
        return (current + (key === "ArrowDown" ? 1 : -1)) % length;
    }
    _hideOptions() {
        this.state.showSearchFields = false;
    }
}
