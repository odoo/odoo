import { Component, computed, proxy, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Domain } from "@web/core/domain";
import { CheckboxItem } from "@web/core/dropdown/checkbox_item";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useNavigation } from "@web/core/navigation/navigation";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { registry } from "@web/core/registry";
import { KeepLast } from "@web/core/utils/concurrency";
import { useAutofocus, useBus, useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { fuzzyTest } from "@web/core/utils/search";
import { SearchBarDropdown } from "@web/search/search_bar_dropdown";
import { SearchBarMenu } from "@web/search/search_bar_menu/search_bar_menu";

const parsers = registry.category("parsers");

const parseValue = (value, fieldType) => {
    const parser = parsers.contains(fieldType) ? parsers.get(fieldType) : (str) => str;
    switch (fieldType) {
        case "date": {
            return serializeDate(parser(value));
        }
        case "datetime": {
            return serializeDateTime(parser(value));
        }
        case "many2one": {
            return value;
        }
        default: {
            return parser(value);
        }
    }
};

const CHAR_FIELDS = ["char", "html", "many2many", "many2one", "one2many", "text", "properties"];
const FOLDABLE_TYPES = ["properties", "many2one", "many2many"];

let nextItemId = 1;
const SUB_ITEMS_DEFAULT_LIMIT = 8;

export const DROPDOWN_CLOSE_DELAY = 10;

export class SearchBar extends Component {
    static template = "web.SearchBar";
    static components = {
        SearchBarMenu,
        SearchBarDropdown,
        CheckboxItem,
        Dropdown,
        DropdownItem,
    };
    props = useProps({
        autofocus: t.boolean().optional(true),
        slots: t
            .object({
                default: t.any().optional(),
                "search-bar-additional-menu": t.any().optional(),
            })
            .optional(),
        toggler: t.object().optional(),
    });
    root = signal.ref();
    facetContainerRef = signal.ref();
    searchViewRef = signal.ref();
    // The input element is either owned by the parent (`inputRef` prop, e.g. so it can
    // focus it itself once mounted) or local, like `Dropdown.menuRef`.
    inputRef = useProps.static(
        "inputRef",
        t.signal(t.ref()).optional(() => signal.ref())
    );

    setup() {
        this.dialogService = useService("dialog");
        this.offlinePlugin = usePlugin(OfflinePlugin);
        this.fields = this.env.searchModel.searchViewFields;
        this.searchItemsFields = this.env.searchModel.getSearchItems((f) => f.type === "field");
        this.ui = useService("ui");
        this.debouncedSearch = useDebounced(
            this.env.searchModel.search.bind(this.env.searchModel),
            500,
            { immediate: true }
        );

        this.visibilityState = proxy(this.props.toggler?.state || { showSearchBar: true });

        // core state
        this.state = proxy({
            expanded: [],
            query: "",
            subItemsLimits: {},
        });

        // derived state
        this.items = proxy([]);
        this.subItems = {};
        this.dateFacetWidths = new WeakMap();

        this.menuRef = signal.ref();
        this.setupFacetNavigation();
        this.inputDropdownState = useDropdownState();
        this.inputDropdownNavOptions = this.getDropdownNavigation();

        this.searchBarDropdownState = useDropdownState();

        this.orm = useService("orm");

        this.keepLast = new KeepLast();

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

        this.popoverWillCloseOnClickAway = (target) => !this.isInputArea(target);

        useBus(this.env.searchModel, "focus-search", () => {
            this.inputRef().focus();
        });
    }

    /**
     * @param {number} id
     * @param {Object}
     */
    getSearchItem(id) {
        return this.env.searchModel.searchItems[id];
    }

    /**
     * @param {number} groupId
     * @returns {Object} the query element of the relative filter active in the group
     */
    getRelativeQueryElem(groupId) {
        const { query } = this.env.searchModel;
        return query.find((q) => this.getSearchItem(q.searchItemId).groupId === groupId);
    }

    /**
     * @param {Object} facet
     * @returns {string | undefined}
     */
    getDateFacetStyle(facet) {
        const width = this.dateFacetWidths.get(this.getRelativeQueryElem(facet.groupId));
        return width && `width: ${width}px`;
    }

    /**
     * @param {Object} [options={}]
     * @param {number[]} [options.expanded]
     * @param {string} [options.query]
     * @param {Object[]} [options.subItems]
     * @returns {Object[]}
     */
    async computeState(options = {}) {
        const query = "query" in options ? options.query : this.state.query;
        const expanded = "expanded" in options ? options.expanded : this.state.expanded;
        const subItems = "subItems" in options ? options.subItems : this.subItems;

        const tasks = [];
        for (const id of expanded) {
            const searchItem = this.getSearchItem(id);
            if (searchItem.type === "field" && searchItem.fieldType === "properties") {
                tasks.push({ id, prom: this.getSearchItemsProperties(searchItem) });
            } else if (!subItems[id]) {
                if (!this.state.subItemsLimits[id]) {
                    this.state.subItemsLimits[id] = SUB_ITEMS_DEFAULT_LIMIT;
                }
                tasks.push({ id, prom: this.computeSubItems(searchItem, query) });
            }
        }

        const prom = this.keepLast.add(Promise.all(tasks.map((task) => task.prom)));

        if (tasks.length) {
            const taskResults = await prom;
            tasks.forEach((task, index) => {
                subItems[task.id] = taskResults[index];
            });
        }

        this.state.expanded = expanded;
        this.state.query = query;
        this.subItems = subItems;

        this.inputRef().value = query;

        const trimmedQuery = this.state.query.trim();

        this.items.length = 0;
        if (!trimmedQuery) {
            return;
        }

        for (const searchItem of this.searchItemsFields) {
            this.items.push(...this.getItems(searchItem, trimmedQuery));
        }

        this.items.push({
            title: _t("Add a custom filter"),
            isAddCustomFilterButton: true,
        });
    }

    /**
     * @param {Object} searchItem
     * @param {string} trimmedQuery
     * @returns {Object[]}
     */
    getItems(searchItem, trimmedQuery) {
        const items = [];

        const isFieldProperty = searchItem.type === "field_property";
        const fieldType = this.getFieldType(searchItem);

        /** @todo do something with respect to localization (rtl) */
        let preposition = this.getPreposition(searchItem);

        if ((isFieldProperty && FOLDABLE_TYPES.includes(fieldType)) || fieldType === "properties") {
            // Do not chose preposition for foldable properties
            // or the properties item itself
            preposition = null;
        }
        if (
            ["boolean", "tags"].includes(fieldType) ||
            (isFieldProperty && fieldType === "selection")
        ) {
            const booleanOptions = [
                [true, _t("Yes")],
                [false, _t("No")],
            ];
            let options;
            if (isFieldProperty) {
                const { selection, tags } = searchItem.propertyFieldDefinition || {};
                options = selection || tags || booleanOptions;
            } else {
                options = booleanOptions;
            }
            for (const [value, label] of options) {
                if (fuzzyTest(trimmedQuery.toLowerCase(), label.toLowerCase())) {
                    items.push({
                        id: nextItemId++,
                        fieldType,
                        searchItemDescription: searchItem.description,
                        preposition,
                        searchItemId: searchItem.id,
                        label,
                        /** @todo check if searchItem.operator is fine (here and elsewhere) */
                        operator: searchItem.operator || "=",
                        value,
                        isFieldProperty,
                    });
                }
            }
            return items;
        }

        let value;
        try {
            value = parseValue(trimmedQuery, fieldType);
        } catch {
            return [];
        }

        const item = {
            id: nextItemId++,
            fieldType,
            searchItemDescription: searchItem.description,
            preposition,
            searchItemId: searchItem.id,
            label: this.state.query,
            operator: searchItem.operator || (CHAR_FIELDS.includes(fieldType) ? "ilike" : "="),
            value,
            isFieldProperty,
        };

        if (isFieldProperty) {
            item.isParent = FOLDABLE_TYPES.includes(fieldType);
            item.unselectable = FOLDABLE_TYPES.includes(fieldType);
            item.propertyItemId = searchItem.propertyItemId;
        } else if (fieldType === "properties") {
            item.isParent = true;
            item.unselectable = true;
        } else if (fieldType === "many2one" || fieldType === "selection") {
            item.isParent = true;
        }

        if (item.isParent) {
            item.isExpanded = this.state.expanded.includes(item.searchItemId);
        }

        items.push(item);

        if (item.isExpanded) {
            if (searchItem.type === "field" && searchItem.fieldType === "properties") {
                for (const subItem of this.subItems[searchItem.id]) {
                    items.push(...this.getItems(subItem, trimmedQuery));
                }
            } else {
                items.push(...this.subItems[searchItem.id]);
            }
        }

        return items;
    }

    getPreposition(searchItem) {
        const fieldType = this.getFieldType(searchItem);
        return ["date", "datetime"].includes(fieldType) ? _t("at") : _t("for");
    }

    getFieldType(searchItem) {
        const { type } =
            searchItem.type === "field_property"
                ? searchItem.propertyFieldDefinition
                : this.fields[searchItem.fieldName];
        const fieldType = type === "reference" ? "char" : type;

        return fieldType;
    }

    /**
     * @param {Object} searchItem
     * @returns {Object[]}
     */
    getSearchItemsProperties(searchItem) {
        return this.env.searchModel.getSearchItemsProperties(searchItem);
    }

    /**
     * @param {Object} searchItem
     * @param {string} query
     * @returns {Object[]}
     */
    async computeSubItems(searchItem, query) {
        const field = this.fields[searchItem.fieldName];
        let options = [];
        let showLoadMore = false;
        if (searchItem.fieldType === "selection") {
            options = field.selection.filter(([_, label]) =>
                fuzzyTest(query.toLowerCase(), label.toLowerCase())
            );
        } else {
            let domain = [];
            if (searchItem.domain) {
                const domainEvalContext = {
                    ...this.env.searchModel.domainEvalContext,
                    ...field.context,
                };
                domain = new Domain(searchItem.domain).toList(domainEvalContext);
            }
            const relation =
                searchItem.type === "field_property"
                    ? searchItem.propertyFieldDefinition.comodel
                    : field.relation;

            const limitToFetch = this.state.subItemsLimits[searchItem.id] + 1;
            options = await this.orm.call(relation, "name_search", [], {
                domain: domain,
                context: { ...this.env.searchModel.globalContext(), ...field.context },
                limit: limitToFetch,
                name: query.trim(),
            });

            if (options.length === limitToFetch) {
                options.pop();
                showLoadMore = true;
            }
        }

        const subItems = [];
        if (options.length) {
            const operator = searchItem.operator || "=";
            for (const [value, label] of options) {
                subItems.push({
                    id: nextItemId++,
                    isChild: true,
                    searchItemId: searchItem.id,
                    value,
                    label,
                    operator,
                });
            }
            if (showLoadMore) {
                subItems.push({
                    id: nextItemId++,
                    isChild: true,
                    searchItemId: searchItem.id,
                    label: _t("Load more"),
                    unselectable: true,
                    loadMore: () => {
                        this.state.subItemsLimits[searchItem.id] += SUB_ITEMS_DEFAULT_LIMIT;
                        const newSubItems = [...this.subItems];
                        newSubItems[searchItem.id] = undefined;
                        this.computeState({ subItems: newSubItems });
                    },
                });
            }
        } else {
            subItems.push({
                id: nextItemId++,
                isChild: true,
                searchItemId: searchItem.id,
                label: _t("(no result)"),
                unselectable: true,
            });
        }
        return subItems;
    }

    /**
     * @param {Object} facet
     */
    removeFacet(facet) {
        this.env.searchModel.deactivateGroup(facet.groupId);
        this.inputRef().focus();
    }

    resetState(options = { focus: true }) {
        this.state.subItemsLimits = {};
        this.computeState({ expanded: [], query: "", subItems: [] });
        if (options.focus) {
            this.inputRef().focus();
        }
    }

    /**
     * @param {Object} item
     */
    selectItem(item) {
        if (item.isAddCustomFilterButton) {
            return this.env.searchModel.spawnCustomFilterDialog({
                onConfirm: () => this.inputDropdownState.close(),
            });
        }

        const searchItem = this.getSearchItem(item.searchItemId);
        if (
            (searchItem.fieldType === "selection" && !item.isChild) ||
            (searchItem.type === "field" && searchItem.fieldType === "properties") ||
            (searchItem.type === "field_property" && item.unselectable)
        ) {
            this.toggleItem(item, !item.isExpanded);
            return;
        }

        if (!item.unselectable) {
            const { searchItemId, fieldType, operator } = item;
            let { label, value } = item;
            if (
                !["selection", "boolean", "tags"].includes(fieldType) &&
                this.state.query !== label &&
                !item.isChild
            ) {
                // The query (the search input) changed but it hasn't been reflected yet in the
                // items (a rendering is scheduled but hasn't been applied to the DOM yet), so select
                // the item but use the current query. Typical usecase is when scanning a barcode,
                // as the keystrokes are closer than when a user uses a regular keyboard.
                label = this.state.query;
                value = parseValue(this.state.query.trim(), fieldType);
            }
            this.env.searchModel.addAutoCompletionValues(searchItemId, { label, operator, value });
        }

        if (item.loadMore) {
            item.loadMore();
        } else {
            this.inputDropdownState.close();
            this.resetState();
        }
    }

    /**
     * @param {Object} item
     * @param {boolean} shouldExpand
     */
    toggleItem(item, shouldExpand) {
        const id = item.searchItemId;
        const expanded = [...this.state.expanded];
        const index = expanded.findIndex((id0) => id0 === id);
        if (shouldExpand === true) {
            if (index < 0) {
                expanded.push(id);
            }
        } else {
            if (index >= 0) {
                expanded.splice(index, 1);
            }
        }
        this.computeState({ expanded });
    }

    setupFacetNavigation() {
        const isFacet = (target) => target && target.classList.contains("o_searchview_facet");

        useNavigation(this.facetContainerRef, {
            shouldFocusChildInput: false,
            getItems: () => {
                if (this.root() && this.inputRef()) {
                    return [
                        ...this.root().querySelectorAll(":scope .o_searchview_facet"),
                        this.inputRef(),
                    ];
                }
                return [];
            },
            hotkeys: {
                enter: {
                    isAvailable: () => !this.inputDropdownState.isOpen,
                    callback: (navigator) => {
                        const el = navigator.activeItem?.el;
                        if (isFacet(el) && el.ariaHasPopup) {
                            el.click();
                        } else {
                            this.debouncedSearch();
                        }
                    },
                },
                arrowdown: {
                    callback: () => this.env.searchModel.trigger("focus-view"),
                },
                backspace: {
                    bypassEditableProtection: true,
                    allowRepeat: false,
                    isAvailable: ({ target }) =>
                        isFacet(target) ||
                        (target.selectionStart === 0 && target.selectionEnd === 0),
                    callback: (navigator) => {
                        const facets = this.env.searchModel.facets;
                        if (isFacet(navigator.activeItem.el)) {
                            this.removeFacet(facets[navigator.activeItemIndex]);
                        } else if (facets.length > 0) {
                            this.removeFacet(facets[facets.length - 1]);
                        }
                    },
                },
                arrowright: {
                    bypassEditableProtection: true,
                    allowRepeat: false,
                    isAvailable: ({ target }) =>
                        isFacet(target) || target.selectionStart === this.state.query.length,
                    callback: (navigator) => {
                        navigator.next();
                        if (navigator.activeItem.el === this.inputRef()) {
                            this.inputRef().setSelectionRange(0, 0);
                        }
                    },
                },
                arrowleft: {
                    bypassEditableProtection: true,
                    isAvailable: ({ target }) => isFacet(target) || target.selectionStart === 0,
                    callback: (navigator) => {
                        navigator.previous();
                        if (navigator.activeItem.el === this.inputRef()) {
                            const inputLength = this.inputRef().value.length;
                            this.inputRef().setSelectionRange(inputLength, inputLength);
                        }
                    },
                },
            },
        });
    }

    /**
     * @returns {import("@web/core/navigation/navigation").NavigationOptions}
     */
    getDropdownNavigation() {
        const isExpansible = (index) => {
            const item = this.items[index];
            return item && item.isParent;
        };

        const isCollapsible = (index) => {
            const item = this.items[index];
            return (
                item && ((item.isParent && item.isExpanded) || item.isChild || item.isFieldProperty)
            );
        };

        return {
            virtualFocus: true,
            getItems: () => this.menuRef()?.querySelectorAll(":scope .o-dropdown-item") ?? [],
            isNavigationAvailable: ({ navigator, target }) =>
                this.inputDropdownState.isOpen &&
                (this.facetContainerRef()?.contains(target) || navigator.contains(target)),
            onUpdated: (navigator) => (this.navigator = navigator),
            onItemActivated: (itemEl) => (this.lastActiveItemId = parseInt(itemEl.id, 10)),
            hotkeys: {
                escape: {
                    callback: () => {
                        this.inputDropdownState.close();
                        this.resetState();
                    },
                },
                arrowright: {
                    bypassEditableProtection: true,
                    allowRepeat: false,
                    isAvailable: ({ navigator }) => isExpansible(navigator.activeItemIndex),
                    callback: (navigator) => {
                        const item = this.items[navigator.activeItemIndex];
                        if (item.isParent) {
                            if (item.isExpanded) {
                                navigator.next();
                            } else {
                                this.toggleItem(item, true);
                            }
                        }
                    },
                },
                arrowleft: {
                    bypassEditableProtection: true,
                    isAvailable: ({ navigator }) => isCollapsible(navigator.activeItemIndex),
                    callback: (navigator) => {
                        const item = this.items[navigator.activeItemIndex];

                        const findIndex = (id) =>
                            this.items.findIndex(
                                (item) => item.isParent && item.searchItemId === id
                            );
                        if (item && item.isParent && item.isExpanded) {
                            this.toggleItem(item, false);
                        } else if (item && item.isChild) {
                            navigator.items[findIndex(item.searchItemId)]?.setActive();
                        } else if (item && item.isFieldProperty) {
                            navigator.items[findIndex(item.propertyItemId)]?.setActive();
                        } else if (this.inputRef().selectionStart === 0) {
                            navigator.items[this.env.searchModel.facets.length - 1]?.setActive();
                        }
                    },
                },
            },
        };
    }

    /**
     * The input can be too narrow to be tapped on small screens, so the blank
     * area around it acts as the input.
     *
     * @param {EventTarget} target
     * @returns {boolean}
     */
    isInputArea(target) {
        return [this.inputRef(), this.facetContainerRef(), this.searchViewRef()].includes(target);
    }

    /**
     * Name of a facet's label, which shows the facet type as an icon.
     */
    getFacetLabel(facet) {
        if (facet.title) {
            return facet.title;
        }
        switch (facet.type) {
            case "filter":
            case "relative":
                return _t("Filter");
            case "groupBy":
                return _t("Group By");
            case "favorite":
                return _t("Favorite");
        }
    }

    //---------------------------------------------------------------------
    // Handlers
    //---------------------------------------------------------------------

    onFacetLabelClick(facet) {
        const clickToOrder = this.env.searchModel.canOrderByCount && facet.type === "groupBy";
        if (clickToOrder) {
            this.env.searchModel.switchGroupBySort();
            return;
        } else if (!facet.domain || facet.type === "relative") {
            return;
        }
        this.env.searchModel.spawnCustomFilterDialog({
            domain: facet.domain,
            groupId: facet.groupId,
        });
    }

    /**
     * @param {PointerEvent} ev
     * @param {Object} facet
     * @param {number} direction
     */
    onDateFacetNavClick(ev, facet, direction) {
        // The facet's width depends on the period, so the search bar would resize and move
        // the arrows away from the mouse: the facet keeps its initial width while shifting
        // its period, and crops its value if needed. The query element is shifted in place
        // and replaced on any other change, which resets its width.
        const queryElem = this.getRelativeQueryElem(facet.groupId);
        if (!this.dateFacetWidths.has(queryElem)) {
            const facetEl = ev.target.closest(".o_searchview_facet");
            this.dateFacetWidths.set(queryElem, facetEl.getBoundingClientRect().width);
        }
        this.env.searchModel.shiftRelativeFilter(facet.groupId, direction);
    }

    /**
     * @param {Object} facet
     */
    onFacetRemove(facet) {
        this.removeFacet(facet);
    }

    onSearchClick() {
        if (!this.inputRef().value.length) {
            this.searchBarDropdownState.open();
        } else {
            this.inputDropdownState.open();
        }
    }

    /**
     * @param {PointerEvent} ev
     */
    onSearchViewClick(ev) {
        if (this.isInputArea(ev.target)) {
            this.inputRef().focus();
            this.onSearchClick();
        }
    }

    /**
     * @param {InputEvent} ev
     */
    onSearchInput(ev) {
        clearTimeout(this.searchDropdownCloseTimeout);

        this.searchBarDropdownState.close();
        const query = ev.target.value;
        if (query.trim()) {
            if (!ev.isComposing) {
                // Protection for IME input
                this.inputDropdownState.open();
            }
            this.computeState({ query, expanded: [], subItems: [] });
        } else if (this.items.length) {
            this.searchDropdownCloseTimeout = setTimeout(() => {
                this.inputDropdownState.close();
                this.resetState();
            }, DROPDOWN_CLOSE_DELAY);
        }
    }

    /**
     * @param {CompositionEvent} ev
     */
    onCompositionEnd(ev) {
        const query = ev.target.value;
        if (query.trim()) {
            // Open dropdown after IME composition is complete
            this.inputDropdownState.open();
        }
    }

    onClickSearchIcon() {
        if (!this.state.query.length) {
            this.debouncedSearch();
        } else {
            const item = this.items.find((item) => item.id === this.lastActiveItemId);
            if (item) {
                this.selectItem(item);
            }
        }
    }

    onInputDropdownChanged(isOpen) {
        if (!isOpen && this.inputRef()) {
            this.resetState({ focus: false });
        } else if (this.navigator) {
            this.navigator.items[0]?.setActive();
        }
    }
}
