import { computed, EventBus, proxy, signal, toRaw, usePlugin } from "@odoo/owl";
import { router } from "@web/core/browser/router";
import { makeContext } from "@web/core/context";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { Domain } from "@web/core/domain";
import { getDefaultDomain } from "@web/core/domain_selector/utils";
import { DomainSelectorDialog } from "@web/core/domain_selector_dialog/domain_selector_dialog";
import { deserializeDate, deserializeDateTime, serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { rpcBus } from "@web/core/network/rpc";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { evaluateExpr } from "@web/core/py_js/py";
import { domainFromTree } from "@web/core/tree_editor/domain_from_tree";
import { user } from "@web/core/user";
import { sortBy } from "@web/core/utils/arrays";
import { useService } from "@web/core/utils/hooks";
import { deepCopy } from "@web/core/utils/objects";
import { hashCode } from "@web/core/utils/strings";
import { SearchArchParser } from "./search_arch_parser";
import {
    constructDateBoundsDomain,
    constructDateDomain,
    constructRelativeDateDomain,
    DEFAULT_INTERVAL,
    getDateBoundsLabel,
    getIntervalOptions,
    getPeriodBounds,
    getPeriodLabel,
    getPeriodOptions,
    getRelativeDateLabel,
    getRelativeFilterOptions,
    INTERVAL_OPTIONS,
    rankInterval,
    yearSelected,
} from "./utils/dates";
import { FACET_COLORS, FACET_ICONS } from "./utils/misc";

const { DateTime } = luxon;

/**
 * @typedef {import("@web/core/context").Context} Context
 * @typedef {import("@web/core/domain").DomainListRepr} DomainListRepr
 * @typedef {import("@web/search/utils/order_by").OrderTerm} OrderTerm
 *
 * @typedef {{
 *  name: string;
 *  type: string;
 *  selection: [string, string][];
 * }} Field
 *
 * @typedef {{
 *  context: Context;
 *  forceSave?: boolean;
 *  invisible: string;
 *  isHandle?: boolean;
 *  onChange: boolean;
 *  readonly: string;
 *  required: string;
 * }} FieldInfo
 *
 * @typedef {{
 *  context: Context;
 *  domain: DomainListRepr;
 *  groupBy: string[];
 *  orderBy: OrderTerm[];
 *  resModel: string;
 *  resId?: number | false;
 *  useSampleModel?: boolean;
 * }} SearchParams
 *
 * @typedef {{
 *  key: string,
 *  facets: Object[];
 *  domain: string;
 *  groupBys: string[];
 * }} Search
 */

const DEFAULT_GROUPBY_ID = -1;

/** @todo rework doc */
// interface SectionCommon { // check optional keys
//     color: string;
//     description: string;
//     errorMsg: [string];
//     enableCounters: boolean;
//     expand: boolean;
//     fieldName: string;
//     icon: string;
//     id: number;
//     limit: number;
//     values: Map<any,any>;
//   }

//   export interface Category extends SectionCommon {
//     type: "category";
//     hierarchize: boolean;
//   }

//   export interface Filter extends SectionCommon {
//     type: "filter";
//     domain: string;
//     groupBy: string;
//     groups: Map<any,any>;
//   }

//   export type Section = Category | Filter;

//   export type SectionPredicate = (section: Section) => boolean;

/**
 * @param {Section} section
 * @returns {boolean}
 */
function hasValues(section) {
    const { errorMsg, type, values } = section;
    if (errorMsg) {
        return true;
    }
    switch (type) {
        case "category": {
            return values && values.size > 1; // false item ignored
        }
        case "filter": {
            return values && values.size > 0;
        }
    }
}

/**
 * Returns a serialised array of the given map with its values being the
 * shallow copies of the original values.
 * @param {Map<any, Object>} map
 * @return {Array[]}
 */
function mapToArray(map) {
    const result = [];
    for (const [key, val] of map) {
        const valCopy = Object.assign({}, val);
        result.push([key, valCopy]);
    }
    return result;
}
/**
 * @param {Array[]}
 * @returns {Map<any, Object>} map
 */
function arraytoMap(array) {
    return new Map(array);
}

/**
 * @param {Function} op
 * @param {Object} source
 * @param {Object} target
 */
function execute(op, source, target) {
    const {
        query,
        nextId,
        nextGroupId,
        nextGroupNumber,
        searchItems,
        searchPanelInfo,
        sections,
        _appliedSearch,
    } = source;

    target.nextGroupId = nextGroupId;
    target.nextGroupNumber = nextGroupNumber;
    target.nextId = nextId;
    target._appliedSearch = _appliedSearch;

    // Filled in place: on import, the target is the search model, whose
    // containers are reactive and must not be replaced by raw values.
    if (query) {
        target.query.length = 0;
        target.query.push(...query);
    }
    if (searchItems) {
        for (const key in target.searchItems) {
            delete target.searchItems[key];
        }
        Object.assign(target.searchItems, searchItems);
    }

    target.searchPanelInfo = searchPanelInfo;

    target.sections = op(sections);
    for (const [, section] of target.sections) {
        section.values = op(section.values);
        if (section.groups) {
            section.groups = op(section.groups);
            for (const [, group] of section.groups) {
                group.values = op(group.values);
            }
        }
    }
}

//--------------------------------------------------------------------------
// Global constants/variables
//--------------------------------------------------------------------------

const FAVORITE_PRIVATE_GROUP = 1;
const FAVORITE_SHARED_GROUP = 2;

// Maps a search item type to the facet type used for icon/color/separator.
// Types absent from this map fall back to the search item type itself.
const FACET_TYPES = {
    field: "field",
    field_property: "field",
    groupBy: "groupBy",
    dateGroupBy: "groupBy",
    dateFilter: "filter",
    parentFilter: "filter",
    relativeFilter: "relative",
};

const DATE_SEARCH_ITEM_TYPES = ["dateFilter", "dateGroupBy", "relativeFilter"];

export class SearchModel extends EventBus {
    query = proxy([]);
    searchItems = proxy({});

    _groupByState = signal.Object({ defaultGroupBy: undefined, globalGroupBy: [] });
    _groupBy = computed(() => (this.searchMenuTypes.has("groupBy") ? this._getGroupBy() : []));

    constructor(env, services, args) {
        super();
        this.env = env;
        this.setup(services, args);
    }

    setup(services) {
        // services
        this.debugMode = usePlugin(DebugModePlugin);
        this.offlinePlugin = usePlugin(OfflinePlugin);

        const { field: fieldService, orm, view, dialog, treeProcessor } = services;
        this.orm = orm;
        this.fieldService = fieldService;
        this.viewService = view;
        this.treeProcessor = treeProcessor;
        this.dialog = dialog;
        this.orderByCount = false;
        this.notificationService = useService("notification");

        // used to manage search items related to date/datetime fields
        this.referenceMoment = DateTime.local();
        this.intervalOptions = getIntervalOptions();
        this.categoriesLoadId = 0;
        this.filtersLoadId = 0;
    }

    /**
     *
     * @param {Object} config
     * @param {string} config.resModel
     *
     * @param {string} [config.searchViewArch="<search/>"]
     * @param {Object} [config.searchViewFields={}]
     * @param {number|false} [config.searchViewId=false]
     * @param {Object[]} [config.irFilters=[]]
     *
     * @param {boolean} [config.activateFavorite=true]
     * @param {Object} [config.context={}]
     * @param {Array} [config.domain=[]]
     * @param {Array} [config.dynamicFilters=[]]
     * @param {string[]} [config.groupBy=[]]
     * @param {boolean} [config.loadIrFilters=false]
     * @param {boolean} [config.hideDateSearchItems=false]
     * @param {boolean} [config.display.searchPanel=true]
     * @param {OrderTerm[]} [config.orderBy=[]]
     * @param {string[]} [config.searchMenuTypes=["filter", "groupBy", "favorite"]]
     * @param {Object} [config.state]
     */
    async load(config) {
        const { resModel } = config;
        if (!resModel) {
            throw Error(`SearchModel config should have a "resModel" key`);
        }
        this.resModel = resModel;

        // used to avoid useless recomputations
        this._reset();

        const { context, domain, groupBy, hideCustomGroupBy, hideDateSearchItems, orderBy } =
            config;

        this.globalContext = toRaw(Object.assign({}, context));
        this.globalDomain = domain || [];
        this.globalGroupBy = groupBy || [];
        this.globalOrderBy = orderBy || [];
        this.hideCustomGroupBy = hideCustomGroupBy;
        this.hideDateSearchItems = hideDateSearchItems || false;

        this.searchMenuTypes = new Set(config.searchMenuTypes || ["filter", "groupBy", "favorite"]);
        this.canOrderByCount = config.canOrderByCount;
        this.defaultGroupBy = config.defaultGroupBy;

        let { irFilters, loadIrFilters, searchViewArch, searchViewFields, searchViewId } = config;
        const loadSearchView =
            searchViewId !== undefined &&
            (!searchViewArch || !searchViewFields || (!irFilters && loadIrFilters));

        const searchViewDescription = {};
        if (loadSearchView) {
            const result = await this.viewService.loadViews(
                {
                    context: this.globalContext,
                    resModel,
                    views: [[searchViewId, "search"]],
                },
                {
                    actionId: this.env.config.actionId,
                    embeddedActionId: this.env.config.currentEmbeddedActionId,
                    loadIrFilters: loadIrFilters || false,
                }
            );
            Object.assign(searchViewDescription, result.views.search);
            searchViewFields = searchViewFields || result.fields;
        }
        if (searchViewArch) {
            searchViewDescription.arch = searchViewArch;
        }
        if (irFilters) {
            searchViewDescription.irFilters = irFilters;
        }
        if (searchViewId !== undefined) {
            searchViewDescription.viewId = searchViewId;
        }
        this.searchViewArch = searchViewDescription.arch || "<search/>";
        this.searchViewFields = searchViewFields || {};
        if (searchViewDescription.irFilters) {
            this.irFilters = searchViewDescription.irFilters;
        }
        if (searchViewDescription.viewId !== undefined) {
            this.searchViewId = searchViewDescription.viewId;
        }

        const { searchDefaults, searchPanelDefaults } =
            this._extractSearchDefaultsFromGlobalContext();

        if (config.state) {
            this._importState(config.state);
            this.__legacyParseSearchPanelArchAnyway(searchViewDescription, searchViewFields);
            this.display = this._getDisplay(config.display);
            this._reconciliateFavorites();
            if (!this.searchPanelInfo.loaded) {
                return this._restoreSections();
            }
            return;
        }

        this.blockNotification = true;

        for (const key in this.searchItems) {
            delete this.searchItems[key];
        }
        this.query.length = 0;

        this.nextId = 1;
        this.nextGroupId = 1;
        this.nextGroupNumber = 1;

        const parser = new SearchArchParser(
            searchViewDescription,
            searchViewFields,
            searchDefaults,
            searchPanelDefaults
        );
        const { labels, preSearchItems, searchPanelInfo, sections } = parser.parse();

        this.searchPanelInfo = { ...searchPanelInfo, loaded: false, shouldReload: false };

        await Promise.all(labels.map((cb) => cb(this.orm)));

        // prepare search items (populate this.searchItems)
        for (const preGroup of preSearchItems || []) {
            this._createGroupOfSearchItems(preGroup);
        }
        this.nextGroupNumber =
            1 + Math.max(...Object.values(this.searchItems).map((i) => i.groupNumber || 0), 0);

        const { dynamicFilters } = config;
        if (dynamicFilters) {
            this._createGroupOfDynamicFilters(dynamicFilters);
        }

        const defaultFavoriteId = this._createGroupOfFavorites(this.irFilters || []);

        // Activate filters if necessary (from url or saved filters)
        const { domain: urlDomain, groupBy: urlGroupBy, orderBy: urlOrderBy } = router.current;
        let useUrl = urlDomain || urlGroupBy || urlOrderBy;
        if (useUrl) {
            useUrl = this._tryApplySharedFilters(urlDomain, urlGroupBy, urlOrderBy); // Returns False if no filters could be activated
        }
        if (!useUrl) {
            const activateFavorite = "activateFavorite" in config ? config.activateFavorite : true;
            this._activateDefaultSearchItems(activateFavorite ? defaultFavoriteId : null);
        }

        // prepare search panel sections

        /** @type Map<number,Section> */
        this.sections = new Map(sections || []);
        this.display = this._getDisplay(config.display);

        if (this.display.searchPanel) {
            /** @type DomainListRepr */
            this.searchDomain = this._getDomain({ withSearchPanel: false });
            this.sectionsPromise = this._fetchSections(this.categories, this.filters).then(() => {
                for (const { fieldName, values } of this.filters) {
                    const filterDefaults = searchPanelDefaults[fieldName] || [];
                    for (const valueId of filterDefaults) {
                        const value = values.get(valueId);
                        if (value) {
                            value.checked = true;
                        }
                    }
                }
            });
            if (Object.keys(searchPanelDefaults).length || this._shouldWaitForData(false)) {
                await this.sectionsPromise;
            }
        }

        this.blockNotification = false;
    }

    /**
     * @param {Object} [config={}]
     * @param {Object} [config.context={}]
     * @param {Array} [config.domain=[]]
     * @param {string[]} [config.groupBy=[]]
     * @param {OrderTerm[]} [config.orderBy=[]]
     */
    async reload(config = {}) {
        this._reset();

        const { context, domain, groupBy, orderBy } = config;

        this.globalContext = Object.assign({}, context);
        this.globalDomain = domain || [];
        this.globalGroupBy = groupBy || [];
        this.globalOrderBy = orderBy || [];

        this._extractSearchDefaultsFromGlobalContext();

        await this._reloadSections();
    }

    //--------------------------------------------------------------------------
    // Getters
    //--------------------------------------------------------------------------

    /**
     * @returns {Category[]}
     */
    get categories() {
        return [...this.sections.values()].filter((s) => s.type === "category");
    }

    /**
     * @returns {Context} should be imported from context.js?
     */
    get context() {
        if (!this._context) {
            this._context = makeContext([this.globalContext, this._getContext()]);
        }
        return deepCopy(this._context);
    }

    /**
     * @returns {DomainListRepr}
     */
    get domain() {
        if (!this._domain) {
            this._domain = this._getDomain();
        }
        return deepCopy(this._domain);
    }

    /**
     * @returns {string}
     */
    get domainString() {
        return this._getDomain({ raw: true }).toString();
    }

    get domainEvalContext() {
        return Object.assign({}, this.globalContext, user.context);
    }

    get facets() {
        const facets = [];
        for (const facet of this._getFacets()) {
            if (facet.type === "groupBy" && !this.searchMenuTypes.has(facet.type)) {
                continue;
            }
            facets.push(facet);
        }
        return facets;
    }

    /**
     * @returns {Filter[]}
     */
    get filters() {
        return [...this.sections.values()].filter((s) => s.type === "filter");
    }

    get defaultGroupBy() {
        return this._groupByState().defaultGroupBy;
    }

    set defaultGroupBy(groupBy) {
        this._groupByState().defaultGroupBy = groupBy;
    }

    get globalGroupBy() {
        return this._groupByState().globalGroupBy;
    }

    set globalGroupBy(groupBy) {
        this._groupByState().globalGroupBy = groupBy;
    }

    /**
     * @returns {string[]}
     */
    get groupBy() {
        return deepCopy(this._groupBy());
    }

    /**
     * @returns {OrderTerm[]}
     */
    get orderBy() {
        if (!this._orderBy) {
            this._orderBy = this._getOrderBy();
        }
        return deepCopy(this._orderBy);
    }

    //--------------------------------------------------------------------------
    // Public
    //--------------------------------------------------------------------------

    /**
     * Activate a filter of type 'field' with given filterId with
     * 'autocompleteValues' value, label, and operator.
     * @param {Object}
     */
    addAutoCompletionValues(searchItemId, autocompleteValue) {
        const searchItem = this.searchItems[searchItemId];
        if (!["field", "field_property"].includes(searchItem.type)) {
            return;
        }
        const { label, value, operator } = autocompleteValue;
        const queryElem = this.query.find(
            (queryElem) =>
                queryElem.searchItemId === searchItemId &&
                "autocompleteValue" in queryElem &&
                queryElem.autocompleteValue.value === value &&
                queryElem.autocompleteValue.operator === operator
        );
        if (!queryElem) {
            this.query.push({ searchItemId, autocompleteValue });
        } else {
            queryElem.autocompleteValue.label = label; // seems related to old stuff --> should be useless now
        }
        this._notify();
    }

    /**
     * Apply the given search. Typically called offline, with a Search that has
     * been previously obtained through @getCurrentSearch.
     *
     * @param {Search} search
     */
    applySearch(search) {
        this.query.length = 0; // remove everything
        this._appliedSearch = search;
        const { domain, groupBys } = search;
        if (domain !== "[]") {
            search.facets.forEach((facet) => {
                if (!["field", "filter", "favorite", "relative"].includes(facet.type)) {
                    return;
                }
                let description = facet.values.join(` ${facet.separator} `);
                if (facet.type === "field") {
                    description = `${facet.title} ${description}`;
                }
                this.searchItems[this.nextId] = {
                    id: this.nextId,
                    groupId: this.nextGroupId,
                    groupNumber: this.nextGroupNumber,
                    type: facet.type === "favorite" ? "favorite" : "filter",
                    description,
                    domain: facet.domain,
                    orderBy: [],
                    name: `offline filter ${this.nextId}`,
                    invisible: "True",
                };
                this.query.push({ searchItemId: this.nextId });
                this.nextId++;
                this.nextGroupId++;
                this.nextGroupNumber++;
            });
        }
        this._toggleGroupBys(groupBys);
        this._notify();
    }

    /**
     * Remove all the query elements from query, except the hidden ones.
     */
    clearQuery() {
        this.#clearVisibleQuery();
        this.orderByCount = false;
        this._notify();
    }

    /**
     * Create a new filter of type 'favorite' and activate it.
     * A new group containing only that filter is created.
     * The query is emptied before activating the new favorite.
     * @param {Object} params
     * @returns {Promise}
     */
    async createNewFavorite(params) {
        const { preFavorite, irFilter } = this._getIrFilterDescription(params);
        const serverSideId = await this._createIrFilters(irFilter);

        // before the filter cache was cleared!
        this.blockNotification = true;
        this.clearQuery();
        const favorite = {
            ...preFavorite,
            type: "favorite",
            id: this.nextId,
            groupId: this.nextGroupId,
            groupNumber:
                preFavorite.userIds.length === 1 ? FAVORITE_PRIVATE_GROUP : FAVORITE_SHARED_GROUP,
            removable: true,
            serverSideId,
        };
        this.searchItems[this.nextId] = favorite;
        this.query.push({ searchItemId: this.nextId });
        this.nextGroupId++;
        this.nextId++;
        this.blockNotification = false;
        this._notify();
        return serverSideId;
    }

    async _createIrFilters(irFilter) {
        const serverSideIds = await this.orm.call("ir.filters", "create_filter", [irFilter]);
        rpcBus.trigger("CLEAR-CACHES", "get_views");
        return serverSideIds[0];
    }

    /**
     * Create new search items of type 'filter' and activate them.
     * A new group containing only those filters is created.
     */
    createNewFilters(prefilters) {
        if (!prefilters.length) {
            return [];
        }
        prefilters.forEach((preFilter) => {
            const filter = Object.assign(preFilter, {
                groupId: this.nextGroupId,
                groupNumber: this.nextGroupNumber,
                id: this.nextId,
                type: "filter",
            });
            this.searchItems[this.nextId] = filter;
            this.query.push({ searchItemId: this.nextId });
            this.nextId++;
        });
        this.nextGroupId++;
        this.nextGroupNumber++;
        this._notify();
    }

    /**
     * Create a new filter of type 'groupBy' or 'dateGroupBy' and activate it.
     * It is added to the unique group of groupbys.
     * @param {string} fieldName
     * @param {Object} [param]
     * @param {string} [param.interval=DEFAULT_INTERVAL]
     * @param {boolean} [param.invisible=false]
     */
    createNewGroupBy(fieldName, { interval, invisible } = {}) {
        const field = this.searchViewFields[fieldName];
        const { string, type: fieldType } = field;
        const firstGroupBy = Object.values(this.searchItems).find((f) => f.type === "groupBy");
        const preSearchItem = {
            description: string || fieldName,
            fieldName,
            fieldType,
            groupId: firstGroupBy ? firstGroupBy.groupId : this.nextGroupId++,
            groupNumber: this.nextGroupNumber,
            id: this.nextId,
            custom: true,
        };
        if (invisible) {
            preSearchItem.invisible = "True";
        }
        if (["date", "datetime"].includes(fieldType)) {
            this.searchItems[this.nextId] = Object.assign(
                { type: "dateGroupBy", defaultIntervalId: interval || DEFAULT_INTERVAL },
                preSearchItem
            );
            this.toggleDateGroupBy(this.nextId);
        } else {
            this.searchItems[this.nextId] = Object.assign({ type: "groupBy" }, preSearchItem);
            this.toggleSearchItem(this.nextId);
        }
        this.nextGroupNumber++; // FIXME: with this, all subsequent added groups are in different groups (visually)
        this.nextId++;
        this._notify();
    }

    /**
     * Deactivate a group with provided groupId, i.e. delete the query elements
     * with given groupId.
     */
    deactivateGroup(groupId) {
        if (groupId === DEFAULT_GROUPBY_ID) {
            this.defaultGroupBy = undefined;
            this._notify();
            return;
        }
        this._filterQuery((item) => {
            const searchItem = this.searchItems[item.searchItemId];
            return searchItem.groupId !== groupId || this.#isHidden(searchItem);
        });
        this._checkOrderByCountStatus();
        this._notify();
    }

    /**
     * @returns {Object}
     */
    exportState() {
        const state = { query: [], searchItems: {} };
        execute(mapToArray, this, state);
        state.searchPanelInfo = { ...state.searchPanelInfo, loaded: false };
        for (const [, section] of state.sections) {
            if (section.type === "category") {
                section.values = section.values.filter(([id]) => id === false);
                section.rootIds = [false];
            } else {
                const isChecked = ([, value]) => value.checked;
                section.values = section.values.filter(isChecked);
                if (section.groups) {
                    section.groups = section.groups.filter(
                        ([, group]) => group.state || group.values.some(isChecked)
                    );
                    for (const [, group] of section.groups) {
                        group.values = group.values.filter(isChecked);
                    }
                }
            }
        }
        return state;
    }

    /**
     * Returns the current search, which can then be re-applied in the future,
     * when being offline, with @applySearch.
     *
     * @returns Search
     */
    getCurrentSearch() {
        if (!this.offlinePlugin.isOffline()) {
            delete this._appliedSearch;
        } else if (this._appliedSearch) {
            return this._appliedSearch;
        }
        const { preFavorite } = this._getIrFilterDescription();
        const { domain, groupBys } = preFavorite; // TODO: handle orderBy ?
        const key = hashCode(`${JSON.stringify(domain)},${JSON.stringify(groupBys)}}`);
        return {
            key,
            facets: this.facets,
            domain,
            groupBys,
        };
    }

    getIrFilterValues(params) {
        const { irFilter } = this._getIrFilterDescription(params);
        return irFilter;
    }

    getPreFavoriteValues(params) {
        const { preFavorite } = this._getIrFilterDescription(params);
        return preFavorite;
    }

    /**
     * Return an array containing enriched copies of all searchElements or of those
     * satifying the given predicate if any
     * @param {Function} [predicate]
     * @returns {Object[]}
     */
    getSearchItems(predicate) {
        const searchItems = [];
        for (const searchItem of Object.values(this.searchItems)) {
            if (this.#isHidden(searchItem)) {
                continue;
            }
            const enrichedSearchitem = this._enrichItem(searchItem);
            if (enrichedSearchitem) {
                const isInvisible =
                    "invisible" in searchItem &&
                    evaluateExpr(searchItem.invisible, this.domainEvalContext);
                if (!isInvisible && (!predicate || predicate(enrichedSearchitem))) {
                    searchItems.push(enrichedSearchitem);
                }
            }
        }
        if (searchItems.some((f) => f.type === "favorite")) {
            searchItems.sort((f1, f2) => f1.groupNumber - f2.groupNumber);
        }
        return searchItems;
    }

    /**
     * Returns a sorted list of a copy of all sections. This list can be
     * filtered by a given predicate.
     * @param {SectionPredicate} [predicate] used to determine
     *      which subsets of sections is wanted
     * @returns {Section[]}
     */
    getSections(predicate) {
        let sections = [...this.sections.values()].map((section) =>
            Object.assign({}, section, { empty: !hasValues(section) })
        );
        if (predicate) {
            sections = sections.filter(predicate);
        }
        return sections.sort((s1, s2) => s1.index - s2.index);
    }

    search() {
        this.trigger("update");
    }

    async splitAndAddDomain(domain, groupId) {
        const group = groupId ? this._getGroups().find((g) => g.id === groupId) : null;
        let context;
        if (group) {
            const contexts = [];
            for (const activeItem of group.activeItems) {
                const context = this._getSearchItemContext(activeItem);
                if (context) {
                    contexts.push(context);
                }
            }
            context = makeContext(contexts);
        }

        const tree = await this.treeProcessor.treeFromDomain(
            this.resModel,
            domain,
            !this.debugMode.isActive()
        );
        const trees =
            !tree.negate &&
            tree.type === "connector" &&
            tree.value === "&" &&
            tree.children.length > 0
                ? tree.children
                : [tree];
        const promises = trees.map(async (tree) => {
            const [description, tooltip] = await Promise.all([
                this.treeProcessor.getDomainTreeDescription(this.resModel, tree),
                this.treeProcessor.getDomainTreeTooltip(this.resModel, tree),
            ]);
            const preFilter = {
                description,
                tooltip,
                domain: domainFromTree(tree),
                invisible: "True",
                type: "filter",
            };
            if (context) {
                preFilter.context = context;
            }
            return preFilter;
        });

        const preFilters = await Promise.all(promises);

        this.blockNotification = true;

        let queryItemIndex;
        if (group) {
            const firstActiveItem = group.activeItems[0];
            const firstSearchItem = this.searchItems[firstActiveItem.searchItemId];
            queryItemIndex = this.query.findIndex(
                (queryElem) => queryElem.searchItemId === firstActiveItem.searchItemId
            );
            const { type } = firstSearchItem;
            if (type === "favorite") {
                const activeItemGroupBys = this._getSearchItemGroupBys(firstActiveItem);
                let createNewGroupBys = Boolean(activeItemGroupBys.length);
                if (
                    createNewGroupBys &&
                    this.defaultGroupBy &&
                    this.env.config.viewType === "kanban"
                ) {
                    const currentGroupBy = this._getGroupBy({ fallbackOnDefault: false });
                    if (JSON.stringify(currentGroupBy) === JSON.stringify(this.defaultGroupBy)) {
                        createNewGroupBys = false;
                    }
                }
                if (createNewGroupBys) {
                    for (const activeItemGroupBy of activeItemGroupBys) {
                        const [fieldName, interval] = activeItemGroupBy.split(":");
                        this.createNewGroupBy(fieldName, { interval, invisible: true });
                    }
                    const index = this.query.length - activeItemGroupBys.length;
                    const trail = this.query.slice(index);
                    const lead = this.query.slice(0, index);
                    this.query.length = 0;
                    this.query.push(...trail, ...lead);
                }
            }
            this.deactivateGroup(groupId);
        }

        const queryLength = this.query.length;
        for (const preFilter of preFilters) {
            this.createNewFilters([preFilter]);
        }
        const queryElems = this.query.slice(queryLength);

        if (queryItemIndex >= 0) {
            this.query.splice(queryItemIndex, 0, ...queryElems);
        }

        this.blockNotification = false;

        this._notify();
    }

    async loadLazyParentFilter(itemId) {
        const searchItem = this.searchItems[itemId];
        if (searchItem.optionsParams.fieldType === "selection") {
            const field = this.searchViewFields[searchItem.optionsParams.fieldName];
            const values = field.selection;
            const options = searchItem.optionsParams.customOptions;
            for (const val of values) {
                options.push({
                    description: val[1],
                    domain: Domain.and([
                        searchItem.domain,
                        `[('${searchItem.optionsParams.fieldName}', '=', '${val[0]}')]`,
                    ]).toString(),
                    id: `custom_${val[1].toLowerCase()}_${searchItem.optionsParams.fieldName}`,
                    type: "innerFilter",
                });
            }
        }
        if (["many2many", "many2one"].includes(searchItem.optionsParams.fieldType)) {
            await this.loadMoreOptions(itemId);
        }
        delete searchItem.optionsParams.toBeLoaded;
    }

    async loadMoreOptions(itemId) {
        const searchItem = this.searchItems[itemId];
        const field = this.searchViewFields[searchItem.optionsParams.fieldName];
        if (searchItem.optionsParams.limit) {
            searchItem.optionsParams.limit *= 2;
        } else {
            searchItem.optionsParams.limit = 8;
        }
        const res = await this.orm
            .cache({ type: "disk" })
            .webSearchRead(
                field.relation,
                new Domain(searchItem.optionsParams.domain).toList(this.context),
                {
                    specification: {
                        id: {},
                        display_name: {},
                    },
                    limit: searchItem.optionsParams.limit,
                }
            );
        searchItem.optionsParams.count = res.length;
        const values = res.records.map((r) => [r.id, r.display_name]);
        const options = [];
        for (const val of values) {
            options.push({
                description: val[1],
                domain: Domain.and([
                    searchItem.domain,
                    `[('${searchItem.optionsParams.fieldName}', '=', ${val[0]})]`,
                ]).toString(),
                id: `custom_${val[1].toLowerCase()}_${searchItem.optionsParams.fieldName}`,
                type: "innerFilter",
            });
        }
        searchItem.optionsParams.customOptions = options;
    }

    /**
     * Set the active value id of a given category.
     * @param {number} sectionId
     * @param {number} valueId
     */
    toggleCategoryValue(sectionId, valueId) {
        const category = this.sections.get(sectionId);
        category.activeValueId = valueId;
        this._notify();
    }

    /**
     * Loads the next children of a value of a category (the roots if no
     * value is given), when they haven't all been fetched yet.
     * @param {number} sectionId
     * @param {number|false} [valueId=false]
     */
    async loadCategoryChildren(sectionId, valueId = false) {
        const category = this.sections.get(sectionId);
        const parent = valueId === false ? null : category.values.get(valueId);
        const loadedIds = parent
            ? parent.childrenIds
            : category.rootIds.filter((id) => id !== false);
        const result = await this.orm.call(
            this.resModel,
            "search_panel_select_range",
            [category.fieldName],
            {
                ...this._getCategoryRangeKwargs(
                    category,
                    this._getFilterDomain(),
                    this.searchDomain
                ),
                depth: 3,
                offset: loadedIds.length,
                parent_id: valueId,
            }
        );
        this._addCategoryChildren(sectionId, result);
        if (parent) {
            parent.__child_count = result.child_count;
        } else {
            category.childCount = result.child_count;
        }
    }

    /**
     * Adds the values fetched by `loadCategoryChildren` to the tree.
     * @param {number} sectionId
     * @param {Object} result
     */
    _addCategoryChildren(sectionId, result) {
        const category = this.sections.get(sectionId);
        for (const value of result.values) {
            if (category.values.has(value.id)) {
                continue;
            }
            const parentId = value[result.parent_field] || false;
            category.values.set(value.id, Object.assign({}, value, { childrenIds: [], parentId }));
            if (parentId) {
                category.values.get(parentId).childrenIds.push(value.id);
            } else {
                category.rootIds.push(value.id);
            }
        }
    }

    /**
     * Toggle a filter value of a given section. The value will be set
     * to "forceTo" if provided, else it will be its own opposed value.
     * @param {number} sectionId
     * @param {number[]} valueIds
     * @param {boolean} [forceTo=null]
     */
    toggleFilterValues(sectionId, valueIds, forceTo = null) {
        const filter = this.sections.get(sectionId);
        for (const valueId of valueIds) {
            const value = filter.values.get(valueId);
            value.checked = forceTo === null ? !value.checked : forceTo;
        }
        this._notify();
    }

    /**
     * Clears all values from the provided sections
     * @param {array} sectionIds
     */
    clearSections(sectionIds) {
        for (const sectionId of sectionIds) {
            const section = this.sections.get(sectionId);
            if (section.type === "category") {
                section.activeValueId = false;
            } else {
                for (const [, value] of section.values) {
                    value.checked = false;
                }
            }
        }
        this._notify();
    }

    /**
     * Activate or deactivate the simple filter with given filterId, i.e.
     * add or remove a corresponding query element.
     */
    toggleSearchItem(searchItemId) {
        const searchItem = this.searchItems[searchItemId];
        if (searchItem.isInvalid) {
            return;
        }
        switch (searchItem.type) {
            case "dateFilter":
            case "dateGroupBy":
            case "parentFilter":
            case "field_property":
            case "field": {
                return;
            }
        }
        const index = this.query.findIndex((queryElem) => queryElem.searchItemId === searchItemId);
        if (index >= 0) {
            this.query.splice(index, 1);
            this._checkOrderByCountStatus();
        } else {
            if (searchItem.type === "favorite") {
                this.#clearVisibleQuery();
            }
            this.query.push({ searchItemId });
        }
        this._notify();
    }

    /**
     * Toggle several simple filters with a single notification.
     *
     * @param {number[]} searchItemIds
     * @param {Object} [options]
     * @param {boolean} [options.clear=false] clear the query first
     */
    toggleSearchItems(searchItemIds, { clear = false } = {}) {
        this.blockNotification = true;
        if (clear) {
            this.clearQuery();
        }
        for (const searchItemId of searchItemIds) {
            this.toggleSearchItem(searchItemId);
        }
        this.blockNotification = false;
        this._notify();
    }

    /**
     * Replace the query by the default favorite, or the default filters of the action.
     */
    restoreDefaultSearchItems() {
        const favorites = Object.values(this.searchItems).filter(
            (item) => item.type === "favorite" && item.isDefault
        );
        const defaultFavorite =
            favorites.find((item) => item.groupNumber === FAVORITE_PRIVATE_GROUP) || favorites[0];
        this.blockNotification = true;
        this.clearQuery();
        this._activateDefaultSearchItems(defaultFavorite?.id);
        this.blockNotification = false;
        this._notify();
    }

    /**
     * Used to toggle a query element.
     * This can impact the query in various form, e.g. add/remove other query elements
     * in case the filter is of type 'filter'.
     */
    toggleParentFilter(searchItemId, generatorId) {
        const searchItem = this.searchItems[searchItemId];
        if (searchItem.type !== "dateFilter" && searchItem.type !== "parentFilter") {
            return;
        }
        const generatorIds = generatorId ? [generatorId] : searchItem.defaultGeneratorIds || [];
        for (const generatorId of generatorIds) {
            const index = this.query.findIndex(
                (queryElem) =>
                    queryElem.searchItemId === searchItemId &&
                    "generatorId" in queryElem &&
                    queryElem.generatorId === generatorId
            );
            if (index >= 0) {
                this.query.splice(index, 1);
                if (searchItem.type === "parentFilter") {
                    continue;
                }
                if (!yearSelected(this._getSelectedGeneratorIds(searchItemId))) {
                    // This is the case where generatorId was the last option
                    // of type 'year' to be there before being removed above.
                    // Since other options of type 'month' or 'quarter' do
                    // not make sense without a year we deactivate all options.
                    this._filterQuery((item) => searchItemId !== item.searchItemId);
                }
            } else {
                // Deactivate other options on this field (prevent "This week" + "February" )
                if (searchItem.relativeFilterId) {
                    this._filterQuery(
                        (queryElem) => queryElem.searchItemId !== searchItem.relativeFilterId
                    );
                }
                if (generatorId.startsWith("custom")) {
                    if (searchItem.type !== "parentFilter") {
                        this._filterQuery((item) => searchItemId !== item.searchItemId);
                    }
                    this.query.push({ searchItemId, generatorId });
                    continue;
                }
                this._filterQuery(
                    (item) =>
                        searchItemId !== item.searchItemId || !item.generatorId.startsWith("custom")
                );
                this.query.push({ searchItemId, generatorId });
                if (!yearSelected(this._getSelectedGeneratorIds(searchItemId))) {
                    // Here we add 'year' as options if no option of type
                    // year is already selected.
                    const { defaultYearId } = getPeriodOptions(
                        this.referenceMoment,
                        searchItem.optionsParams
                    ).find((o) => o.id === generatorId);
                    this.query.push({ searchItemId, generatorId: defaultYearId });
                }
            }
        }
        this._notify();
    }

    toggleDateGroupBy(searchItemId, intervalId) {
        const searchItem = this.searchItems[searchItemId];
        if (searchItem.type !== "dateGroupBy") {
            return;
        }
        intervalId = intervalId || searchItem.defaultIntervalId;
        const index = this.query.findIndex(
            (queryElem) =>
                queryElem.searchItemId === searchItemId &&
                "intervalId" in queryElem &&
                queryElem.intervalId === intervalId
        );
        if (index >= 0) {
            this.query.splice(index, 1);
            this._checkOrderByCountStatus();
        } else {
            this.query.push({ searchItemId, intervalId });
        }
        this._notify();
    }

    toggleRelativeFilter(searchItemId, optionId) {
        const { groupId, dateFilterId } = this.searchItems[searchItemId];
        const alreadyActive = this.query.some(
            (q) => q.searchItemId === searchItemId && q.optionId === optionId && !q.offset
        );

        // Deactivate other filter from same group (prevent "This week" + "February" )
        this._filterQuery((q) => this.searchItems[q.searchItemId].groupId !== groupId);
        if (!alreadyActive) {
            this._filterQuery((q) => q.searchItemId !== dateFilterId);
            this.query.push({ searchItemId, optionId, offset: 0 }); // Activate if it wasn't active before
        }
        this._notify();
    }

    shiftRelativeFilter(groupId, delta) {
        const queryElem = this._getGroupQueryElem(groupId);
        if (queryElem.range) {
            const { range } = queryElem;
            const searchItem = this.searchItems[queryElem.searchItemId];
            const granularity = this._getRangeGranularity(searchItem, range);
            const [start, end] = range.map((day) => deserializeDate(day));
            const days = delta * (end.diff(start, "days").days + 1);
            const bounds = granularity
                ? getPeriodBounds(start.plus({ [granularity]: delta }), granularity)
                : [start.plus({ days }), end.plus({ days })];
            queryElem.range = bounds.map((date) => serializeDate(date));
        } else {
            queryElem.offset = (queryElem.offset || 0) + delta;
        }
        this._notify();
    }

    /**
     * Sets the current period of an option on the relative filter active in the
     * given group.
     * @param {number} groupId
     * @param {string} optionId
     */
    setRelativeFilter(groupId, optionId) {
        this._setRelativeFilterPeriod(groupId, { optionId, offset: 0 });
    }

    /**
     * @param {number} groupId
     * @returns {Object[]} periods selectable for the group's relative filter; an
     *  option is active when its current period is set. Empty when the group is
     *  no longer active: its period menu re-renders on the query change before
     *  being closed.
     */
    getRelativeFilterPeriods(groupId) {
        const queryElem = this.query.find(
            (q) => this.searchItems[q.searchItemId].groupId === groupId
        );
        if (!queryElem) {
            return [];
        }
        const searchItem = this.searchItems[queryElem.searchItemId];
        return searchItem.options.map(({ id, description }) => ({
            id,
            description,
            isActive: queryElem.optionId === id && !queryElem.offset,
        }));
    }

    /**
     * Opens the filter domain editor on the current period of the relative filter
     * active in the given group.
     * @param {number} groupId
     */
    editRelativeFilter(groupId) {
        const queryElem = this._getGroupQueryElem(groupId);
        const searchItem = this.searchItems[queryElem.searchItemId];
        const bounds = this._getRelativeFilterBounds(searchItem, queryElem);
        const domain = constructDateBoundsDomain(searchItem, ...bounds).toString();
        this.spawnCustomFilterDialog({ domain, groupId });
    }

    /**
     * Opens the filter domain editor in a Dialog
     * @param {Object} [options={}]
     * @param {string} [options.domain=false] domain to edit (false to use default domain).
     * @param {number} [options.groupId=false] facet groupId to edit a facet group in place
     * @param {Function} [options.onConfirm] called after the filter is applied
     * */
    spawnCustomFilterDialog({ domain = false, groupId = false, onConfirm } = {}) {
        const create = !groupId; // no facet group to replace: we are adding a new filter
        this.dialog.add(DomainSelectorDialog, {
            resModel: this.resModel,
            defaultConnector: create ? "|" : "&",
            domain: domain || getDefaultDomain(this.searchViewFields),
            context: this.domainEvalContext,
            onConfirm: (nextDomain) => {
                if (nextDomain !== domain || create) {
                    const range = !create && this._getRelativeFilterRange(groupId, nextDomain);
                    if (range) {
                        this._setRelativeFilterPeriod(groupId, { range });
                    } else {
                        this.splitAndAddDomain(nextDomain, groupId);
                    }
                }
                onConfirm?.();
            },
            disableConfirmButton: (domain) => domain === `[]`,
            title: _t("Custom Filter"),
            confirmButtonText: _t("Search"),
            discardButtonText: _t("Discard"),
            isDebugMode: this.debugMode.isActive(),
        });
    }

    switchGroupBySort() {
        if (this.orderByCount === "Desc") {
            this.orderByCount = "Asc";
        } else {
            this.orderByCount = "Desc";
        }
        this._notify();
    }

    /**
     * Generate the searchItems corresponding to the properties.
     * @param {Object} searchItem
     * @returns {Object[]}
     */
    async getSearchItemsProperties(searchItem) {
        if (searchItem.type !== "field" || searchItem.fieldType !== "properties") {
            return [];
        }
        const field = this.searchViewFields[searchItem.fieldName];
        const definitionRecord = field.definition_record;
        const result = await this._fetchPropertiesDefinition(this.resModel, searchItem.fieldName);

        const searchItemIds = new Set();
        const existingFieldProperties = {};
        for (const item of Object.values(this.searchItems)) {
            if (item.type === "field_property" && item.propertyItemId === searchItem.id) {
                existingFieldProperties[item.propertyFieldDefinition.name] = item;
            }
        }

        for (const { definitionRecordId, definitionRecordName, definitions } of result) {
            for (const definition of definitions) {
                if (definition.type === "separator") {
                    continue;
                }
                const existingSearchItem = existingFieldProperties[definition.name];
                if (existingSearchItem) {
                    // already in the list, can happen if we unfold the properties field
                    // open a form view, edit the property and then go back to the search view
                    // the label of the property might have been changed
                    existingSearchItem.description = `${definition.string} (${definitionRecordName})`;
                    searchItemIds.add(existingSearchItem.id);
                    continue;
                }
                const id = this.nextId++;
                const newSearchItem = {
                    id,
                    type: "field_property",
                    fieldName: searchItem.fieldName,
                    propertyDomain: [definitionRecord, "=", definitionRecordId],
                    propertyFieldDefinition: definition,
                    propertyItemId: searchItem.id,
                    description: definitionRecordName
                        ? `${definition.string} (${definitionRecordName})`
                        : definition.string,
                    groupId: this.nextGroupId++,
                };
                if (["many2many", "tags"].includes(definition.type)) {
                    newSearchItem.operator = "in";
                }
                this.searchItems[id] = newSearchItem;
                searchItemIds.add(id);
            }
        }

        return this.getSearchItems((searchItem) => searchItemIds.has(searchItem.id));
    }

    //--------------------------------------------------------------------------
    // Private methods
    //--------------------------------------------------------------------------

    /**
     * Because it require a RPC to get the properties search views items,
     * it's done lazily, only when we need them.
     */
    async fillSearchViewItemsProperty() {
        if (!this.searchViewFields) {
            return;
        }

        const fields = Object.values(this.searchViewFields);

        for (const field of fields) {
            if (field.type !== "properties") {
                continue;
            }

            const result = await this._fetchPropertiesDefinition(this.resModel, field.name);

            const searchItemsNames = Object.values(this.searchItems)
                .filter((item) => item.isProperty && ["groupBy", "dateGroupBy"].includes(item.type))
                .map((item) => item.fieldName);

            for (const { definitionRecordId, definitionRecordName, definitions } of result) {
                // some properties might have been deleted
                const groupNames = definitions.map(
                    (definition) => `group_by_${field.name}.${definition.name}`
                );
                Object.values(this.searchItems).forEach((searchItem) => {
                    if (
                        searchItem.isProperty &&
                        searchItem.definitionRecordId === definitionRecordId &&
                        ["groupBy", "dateGroupBy"].includes(searchItem.type) &&
                        !groupNames.includes(searchItem.name)
                    ) {
                        // we can not just remove the element from the list because index are used as id
                        // so we use a different type to hide it everywhere (until the user refresh his
                        // browser and the item won't be created again)
                        searchItem.type = "group_by_property_deleted";
                    }
                });

                for (const definition of definitions) {
                    // we need the definition of the "field" (fake field, property) to be
                    // in searchViewFields to be able to have the type, it's description, etc
                    // the name of the property is stored as "<properties field name>.<property name>"
                    const fullName = `${field.name}.${definition.name}`;
                    this.searchViewFields[fullName] = {
                        name: fullName,
                        readonly: false,
                        relation: definition.comodel,
                        required: false,
                        searchable: false,
                        selection: definition.selection,
                        sortable: true,
                        store: true,
                        string: definition.string,
                        type: definition.type,
                        relatedPropertyField: field,
                    };

                    if (
                        !searchItemsNames.includes(fullName) &&
                        !["html", "separator"].includes(definition.type)
                    ) {
                        const groupByItem = {
                            description: definition.string,
                            definitionRecordId,
                            definitionRecordName,
                            fieldName: fullName,
                            fieldType: definition.type,
                            isProperty: true,
                            name: `group_by_${field.name}.${definition.name}`,
                            propertyFieldName: field.name,
                            type: ["datetime", "date"].includes(definition.type)
                                ? "dateGroupBy"
                                : "groupBy",
                        };
                        this._createGroupOfSearchItems([groupByItem]);
                    }
                }
            }
        }
    }

    /**
     * Fetch the properties definitions.
     *
     * @param {string} definitionRecordModel
     * @param {string} definitionRecordField
     * @return {Object[]} A list of objects of the form
     *      {
     *          definitionRecordId: <id of the parent record>
     *          definitionRecordName: <display name of the parent record>
     *          definitions: <list of properties definitions>
     *      }
     */
    async _fetchPropertiesDefinition(resModel, fieldName) {
        const domain = [];
        if (this.context.active_id && this.context.active_model) {
            // if the active record is the definition record, show only its
            // properties; otherwise the active id has nothing to do with it
            const fieldDefs = await this.fieldService.loadFields(resModel);
            const { definition_record: definitionRecord } = fieldDefs[fieldName];
            if (fieldDefs[definitionRecord].relation === this.context.active_model) {
                domain.push(["id", "=", this.context.active_id]);
            }
        }

        const definitions = await this.fieldService.loadPropertyDefinitions(
            resModel,
            fieldName,
            domain
        );
        const result = Object.groupBy(
            Object.values(definitions),
            (definition) => definition.record_id
        );
        return Object.entries(result).map(([recordId, definitions]) => ({
            definitionRecordId: parseInt(recordId),
            definitionRecordName: definitions[0]?.record_name,
            definitions,
        }));
    }

    /**
     * Creates 1 "Shared" filter from encoded domain, and 1 grouped filter from groupby +orderBy.
     * Raises notification warning in case of partial or total filter activation error(s).
     * @return {boolean} Success - False if 0 filter activated successfully from url
     */
    _tryApplySharedFilters(urlDomain, urlGroupBy, urlOrderBy) {
        const urlApplyStatus = { anyErrors: false, anySuccess: false };

        this._createUrlFilter(urlDomain, urlApplyStatus);
        this._createUrlGroupBy(urlGroupBy, urlApplyStatus);
        this._createUrlOrderBy(urlOrderBy, urlApplyStatus);

        if (!urlApplyStatus.anySuccess) {
            this.notificationService.add(_t("Shared filters couldn't be applied"), {
                type: "danger",
            });
            return false; // Default back to favorite / default filters
        } else if (urlApplyStatus.anyErrors) {
            this.notificationService.add(_t("Warning: Not all shared filters applied"), {
                type: "warning",
            });
            return true;
        }
        return true;
    }

    /**
     * Creates 1 "Shared" filter from the URL domain.
     * The router already decodes the query string: values are used as is.
     * @param {string} urlDomain - domain from the URL
     * @param {{ anyErrors: boolean, anySuccess: boolean }} urlApplyStatus
     */
    _createUrlFilter(urlDomain, urlApplyStatus) {
        if (!urlDomain) {
            return;
        }
        try {
            this.createNewFilters([
                {
                    description: "Shared",
                    domain: new Domain(urlDomain).toString(),
                    name: "sharedDomainFromUrl",
                },
            ]);
            urlApplyStatus.anySuccess = true;
        } catch {
            urlApplyStatus.anyErrors = true; // Continue trying to parse other search param
        }
    }

    /**
     * Recreates GroupBys (including sub items and order) filter from encoded parameters
     * @param {string} urlGroupBy - JSON list of fields to group by
     * @param {{ anyErrors: boolean, anySuccess: boolean }} urlApplyStatus
     */
    _createUrlGroupBy(urlGroupBy, urlApplyStatus) {
        try {
            const decodedGroupBys = urlGroupBy ? JSON.parse(urlGroupBy) : [];
            if (decodedGroupBys.length === 0) {
                return;
            }
            this._toggleGroupBys(decodedGroupBys);
            urlApplyStatus.anySuccess = true;
        } catch {
            urlApplyStatus.anyErrors = true; // Continue trying to parse other search param
        }
    }

    /**
     * Recreates ordering logic (either from fields or groupBy)
     * @param {string} urlOrderBy - JSON orderBy (can be multiple)
     * @param {{ anyErrors: boolean, anySuccess: boolean }} urlApplyStatus
     */
    _createUrlOrderBy(urlOrderBy, urlApplyStatus) {
        if (!urlOrderBy) {
            return;
        }
        try {
            this.globalOrderBy = JSON.parse(urlOrderBy);
            const orderByCount = this.globalOrderBy.find((o) => o.name == "__count");
            if (orderByCount) {
                this.orderByCount = orderByCount.asc ? "Asc" : "Desc";
            }
            urlApplyStatus.anySuccess = true;
        } catch {
            urlApplyStatus.anyErrors = true; // Continue trying to parse other search param
        }
    }

    /**
     * Activate the default favorite (if any) or all default filters.
     */
    _activateDefaultSearchItems(defaultFavoriteId) {
        if (defaultFavoriteId) {
            // Activate default favorite
            this.toggleSearchItem(defaultFavoriteId);
        } else {
            // Activate default filters
            Object.values(this.searchItems)
                .filter((f) => f.isDefault && f.type !== "favorite")
                .sort((f1, f2) => (f1.defaultRank || 100) - (f2.defaultRank || 100))
                .forEach((f) => {
                    if (f.type === "dateFilter" || f.type === "parentFilter") {
                        this.toggleParentFilter(f.id);
                    } else if (f.type === "relativeFilter") {
                        this.toggleRelativeFilter(f.id, f.defaultOptionId);
                    } else if (f.type === "dateGroupBy") {
                        this.toggleDateGroupBy(f.id);
                    } else if (f.type === "field") {
                        this.addAutoCompletionValues(f.id, f.defaultAutocompleteValue);
                    } else {
                        this.toggleSearchItem(f.id);
                    }
                });
            const defaultSearchGroupBy = this._getGroupBy({ fallbackOnDefault: false });
            if (
                this.env.config.viewType !== "kanban" &&
                !this.globalGroupBy.length &&
                JSON.stringify(defaultSearchGroupBy) === JSON.stringify(this.defaultGroupBy)
            ) {
                this.defaultGroupBy = undefined;
            }
        }
    }

    _checkOrderByCountStatus() {
        if (
            this.orderByCount &&
            !this.query.some((item) =>
                ["dateGroupBy", "groupBy"].includes(this.searchItems[item.searchItemId].type)
            )
        ) {
            this.orderByCount = false;
        }
    }

    /**
     * @param {string} sectionId
     * @param {Object} result
     */
    _createCategoryTree(sectionId, result) {
        const category = this.sections.get(sectionId);
        delete category.errorMsg;
        let { error_msg, parent_field: parentField, values } = result;
        if (error_msg) {
            category.errorMsg = error_msg;
            values = [];
        }
        if (category.hierarchize) {
            category.parentField = parentField;
        }
        if (result.child_count !== undefined) {
            category.childCount = result.child_count;
        }
        for (const value of values) {
            category.values.set(
                value.id,
                Object.assign({}, value, {
                    childrenIds: [],
                    parentId: value[parentField] || false,
                })
            );
        }
        for (const value of values) {
            const { parentId } = category.values.get(value.id);
            if (parentId && category.values.has(parentId)) {
                category.values.get(parentId).childrenIds.push(value.id);
            }
        }
        // collect rootIds
        category.rootIds = [false];
        for (const value of values) {
            const { parentId } = category.values.get(value.id);
            if (!parentId) {
                category.rootIds.push(value.id);
            }
        }
        // Set active value from context
        const valueIds = [false, ...values.map((val) => val.id)];
        this._ensureCategoryValue(category, valueIds);
    }

    /**
     * @param {string} sectionId
     * @param {Object} result
     */
    _createFilterTree(sectionId, result) {
        const filter = this.sections.get(sectionId);
        delete filter.errorMsg;
        let { error_msg, values } = result;
        if (error_msg) {
            filter.errorMsg = error_msg;
            values = [];
        }

        // restore checked property
        values.forEach((value) => {
            const oldValue = filter.values.get(value.id);
            value.checked = oldValue ? oldValue.checked : false;
        });

        filter.values = new Map();
        const groupIds = [];
        if (filter.groupBy) {
            const groups = new Map();
            for (const value of values) {
                const groupId = value.group_id;
                if (!groups.has(groupId)) {
                    if (groupId) {
                        groupIds.push(groupId);
                    }
                    groups.set(groupId, {
                        id: groupId,
                        name: value.group_name,
                        values: new Map(),
                        tooltip: value.group_tooltip,
                        sequence: value.group_sequence,
                        color_index: value.color_index,
                    });
                    // restore former checked state
                    const oldGroup = filter.groups && filter.groups.get(groupId);
                    groups.get(groupId).state = (oldGroup && oldGroup.state) || false;
                }
                groups.get(groupId).values.set(value.id, value);
            }
            filter.groups = groups;
            filter.sortedGroupIds = sortBy(
                groupIds,
                (id) => groups.get(id).sequence || groups.get(id).name
            );
            for (const group of filter.groups.values()) {
                for (const [valueId, value] of group.values) {
                    filter.values.set(valueId, value);
                }
            }
        } else {
            for (const value of values) {
                filter.values.set(value.id, value);
            }
        }
    }

    /**
     * Add filters of type 'filter' determined by the key array dynamicFilters.
     */
    _createGroupOfDynamicFilters(dynamicFilters) {
        const pregroup = dynamicFilters.map((filter) => ({
            groupNumber: this.nextGroupNumber,
            description: filter.description,
            domain: filter.domain,
            isDefault: "is_default" in filter ? filter.is_default : true,
            type: "filter",
        }));
        this.nextGroupNumber++;
        this._createGroupOfSearchItems(pregroup);
    }

    /**
     * Add filters of type 'favorite' determined by the array this.favoriteFilters.
     *
     * The selected default favorite is the first private favorite by name; if
     * there is none, it's the first shared favorite by name.
     */
    _createGroupOfFavorites(irFilters) {
        let privateDefaultId = null;
        let sharedDefaultId = null;
        irFilters.forEach((irFilter) => {
            const favorite = this._irFilterToFavorite(irFilter);
            this._createGroupOfSearchItems([favorite]);
            if (favorite.isDefault) {
                if (favorite.groupNumber === FAVORITE_PRIVATE_GROUP) {
                    privateDefaultId ??= favorite.id;
                } else {
                    sharedDefaultId ??= favorite.id;
                }
            }
        });
        return privateDefaultId || sharedDefaultId;
    }

    /**
     * Using a list (a 'pregroup') of 'prefilters', create new filters in `searchItems`
     * for each prefilter. The new filters belong to a same new group.
     */
    _createGroupOfSearchItems(pregroup) {
        pregroup.forEach((preSearchItem) => {
            const searchItem = Object.assign(preSearchItem, {
                groupId: this.nextGroupId,
                id: this.nextId,
            });
            this.searchItems[this.nextId] = searchItem;
            this.nextId++;
        });
        this.nextGroupId++;

        for (const dateFilterItem of pregroup.filter((item) => item.type === "dateFilter")) {
            const relativeFilterItem = {
                type: "relativeFilter",
                fieldName: dateFilterItem.fieldName,
                fieldType: dateFilterItem.fieldType,
                endFieldName: dateFilterItem.endFieldName,
                endFieldType: dateFilterItem.endFieldType,
                description: dateFilterItem.description,
                options: getRelativeFilterOptions(),
                groupNumber: dateFilterItem.groupNumber,
                groupId: this.nextGroupId,
                id: this.nextId,
                dateFilterId: dateFilterItem.id,
            };
            if (dateFilterItem.defaultRelativeOptionId) {
                relativeFilterItem.defaultOptionId = dateFilterItem.defaultRelativeOptionId;
                if (dateFilterItem.isDefault) {
                    // The default targets a relative option: it is the relative
                    // filter that must be activated, not a period of the date
                    // filter (they are mutually exclusive).
                    relativeFilterItem.isDefault = true;
                    relativeFilterItem.defaultRank = dateFilterItem.defaultRank;
                    delete dateFilterItem.isDefault;
                    delete dateFilterItem.defaultRank;
                }
            }
            dateFilterItem.relativeFilterId = this.nextId;
            this.searchItems[this.nextId] = relativeFilterItem;
            this.nextId++;
            this.nextGroupId++;
        }
    }

    /**
     * Returns null or a copy of the provided filter with additional information
     * used only outside of the control panel model, like in search bar or in the
     * various menus. The value null is returned if the filter should not appear
     * for some reason.
     */
    _enrichItem(searchItem) {
        if (searchItem.type === "field" && searchItem.fieldType === "properties") {
            return { ...searchItem };
        }
        const queryElements = this.query.filter(
            (queryElem) => queryElem.searchItemId === searchItem.id
        );
        const isActive = Boolean(queryElements.length);
        const enrichSearchItem = Object.assign({ isActive }, searchItem);
        function _enrichOptions(options, selectedIds) {
            return options.map((o) => {
                const { description, id, groupNumber } = o;
                const isActive = selectedIds.some((optionId) => optionId === id);
                return { description, id, groupNumber, isActive };
            });
        }
        switch (searchItem.type) {
            case "dateFilter":
                enrichSearchItem.options = _enrichOptions(
                    getPeriodOptions(this.referenceMoment, searchItem.optionsParams),
                    queryElements.map((queryElem) => queryElem.generatorId)
                );
                break;
            case "dateGroupBy":
                enrichSearchItem.options = _enrichOptions(
                    this._getIntervalOptions(searchItem),
                    queryElements.map((queryElem) => queryElem.intervalId)
                );
                break;
            case "parentFilter":
            case "lazyParentFilter":
                enrichSearchItem.options = _enrichOptions(
                    searchItem.optionsParams.customOptions,
                    queryElements.map((queryElem) => queryElem.generatorId)
                );
                break;
            case "relativeFilter":
                enrichSearchItem.options = _enrichOptions(
                    searchItem.options,
                    queryElements
                        .filter((queryElem) => !queryElem.offset)
                        .map((queryElem) => queryElem.optionId)
                );
                break;
            case "field":
            case "field_property":
                enrichSearchItem.autocompleteValues = queryElements.map(
                    (queryElem) => queryElem.autocompleteValue
                );
                break;
        }
        return enrichSearchItem;
    }

    /**
     * Ensures that the active value of a category is one of its own
     * existing values.
     * @param {Category} category
     * @param {number[]} valueIds
     */
    _ensureCategoryValue(category, valueIds) {
        if (!valueIds.includes(category.activeValueId)) {
            category.activeValueId = valueIds[0];
        }
    }

    _extractSearchDefaultsFromGlobalContext() {
        const searchDefaults = {};
        const searchPanelDefaults = {};
        for (const key in this.globalContext) {
            const defaultValue = this.globalContext[key];
            const searchDefaultMatch = /^search_default_(.*)$/.exec(key);
            if (searchDefaultMatch) {
                if (defaultValue) {
                    searchDefaults[searchDefaultMatch[1]] = defaultValue;
                }
                delete this.globalContext[key];
                continue;
            }
            const searchPanelDefaultMatch = /^searchpanel_default_(.*)$/.exec(key);
            if (searchPanelDefaultMatch) {
                searchPanelDefaults[searchPanelDefaultMatch[1]] = defaultValue;
                delete this.globalContext[key];
            }
        }
        return { searchDefaults, searchPanelDefaults };
    }

    /**
     * Fetches values for each category at startup. At reload a category is
     * only fetched if needed.
     * @param {Category[]} categories
     * @returns {Promise} resolved when all categories have been fetched
     */
    async _fetchCategories(categories, update = "always") {
        const filterDomain = this._getFilterDomain();
        const searchDomain = this.searchDomain;
        const categoriesLoadId = ++this.categoriesLoadId;
        await Promise.all(
            categories.map(async (category) => {
                const result = await this.orm
                    .cache({
                        type: "disk",
                        update,
                        callback: (result, hasChanged) => {
                            if (!hasChanged || categoriesLoadId !== this.categoriesLoadId) {
                                return;
                            }
                            this._createCategoryTree(category.id, result);
                            this._reset();
                            this.trigger("update");
                        },
                    })
                    .call(this.resModel, "search_panel_select_range", [category.fieldName], {
                        ...this._getCategoryRangeKwargs(category, filterDomain, searchDomain),
                        depth: Math.max(3, category.depth + 1),
                        ensure_ids: category.activeValueId ? [category.activeValueId] : [],
                        expanded_ids: [...category.values.values()]
                            .filter((value) => value.childrenIds?.length)
                            .map((value) => value.id),
                    });
                const activeValueId = category.activeValueId || false;
                this._createCategoryTree(category.id, result);
                if ((category.activeValueId || false) !== activeValueId) {
                    this._reset();
                    this.trigger("update");
                }
            })
        );
    }

    _getCategoryRangeKwargs(category, filterDomain, searchDomain) {
        return {
            category_domain: this._getCategoryDomain(category.id),
            context: this.globalContext,
            enable_counters: category.enableCounters,
            expand: category.expand,
            filter_domain: filterDomain,
            hierarchize: category.hierarchize,
            limit: category.limit,
            search_domain: searchDomain,
        };
    }

    /**
     * Fetches values for each filter. This is done at startup and at each
     * reload if needed.
     * @param {Filter[]} filters
     * @returns {Promise} resolved when all filters have been fetched
     */
    async _fetchFilters(filters, update = "always") {
        const evalContext = {};
        for (const category of this.categories) {
            evalContext[category.fieldName] = category.activeValueId;
        }
        const categoryDomain = this._getCategoryDomain();
        const searchDomain = this.searchDomain;
        const filtersLoadId = ++this.filtersLoadId;
        await Promise.all(
            filters.map(async (filter) => {
                const result = await this.orm
                    .cache({
                        type: "disk",
                        update,
                        callback: (result, hasChanged) => {
                            if (!hasChanged || filtersLoadId !== this.filtersLoadId) {
                                return;
                            }
                            this._createFilterTree(filter.id, result);
                            this._reset();
                            this.trigger("update");
                        },
                    })
                    .call(this.resModel, "search_panel_select_multi_range", [filter.fieldName], {
                        category_domain: categoryDomain,
                        comodel_domain: new Domain(filter.domain).toList(evalContext),
                        context: this.globalContext,
                        enable_counters: filter.enableCounters,
                        filter_domain: this._getFilterDomain(filter.id),
                        expand: filter.expand,
                        group_by: filter.groupBy || false,
                        group_domain: this._getGroupDomain(filter),
                        limit: filter.limit,
                        search_domain: searchDomain,
                    });
                this._createFilterTree(filter.id, result);
            })
        );
    }

    /**
     * Fetches values for the given categories and filters.
     * @param {Category[]} categoriesToLoad
     * @param {Filter[]} filtersToLoad
     * @returns {Promise} resolved when all categories have been fetched
     */
    async _fetchSections(categoriesToLoad, filtersToLoad, update) {
        await this._fetchCategories(categoriesToLoad, update);
        await this._fetchFilters(filtersToLoad, update);
        this.searchPanelInfo.loaded = true;
    }

    /**
     * @param {(queryItem: any) => boolean} predicate
     */
    _filterQuery(predicate) {
        const oldQuery = this.query.slice();
        this.query.length = 0;
        for (const queryItem of oldQuery) {
            if (predicate(queryItem)) {
                this.query.push(queryItem);
            }
        }
    }

    /**
     * Computes and returns the domain based on the current active
     * categories. If "excludedCategoryId" is provided, the category with
     * that id is not taken into account in the domain computation.
     * @param {string} [excludedCategoryId]
     * @returns {Array[]}
     */
    _getCategoryDomain(excludedCategoryId) {
        const domain = [];
        for (const category of this.categories) {
            if (category.id === excludedCategoryId || !category.activeValueId) {
                continue;
            }
            const field = this.searchViewFields[category.fieldName];
            const operator = field.type === "many2one" && category.parentField ? "child_of" : "=";
            domain.push([category.fieldName, operator, category.activeValueId]);
        }
        return domain;
    }

    /**
     * Construct a single context from the contexts of
     * filters of type 'filter', 'favorite', and 'field'.
     * @returns {Object}
     */
    _getContext() {
        const groups = this._getGroups();
        const contexts = [user.context];
        for (const group of groups) {
            for (const activeItem of group.activeItems) {
                const context = this._getSearchItemContext(activeItem);
                if (context) {
                    contexts.push(context);
                }
            }
        }
        return makeContext(contexts);
    }

    /**
     * Compute the string representation or the description of the current domain associated
     * with a parent filter (such as a date filter) starting from its corresponding query elements.
     */
    _getParentFilterDomain(searchItem, generatorIds, key = "domain") {
        if (searchItem.type === "dateFilter") {
            const dateFilterRange = constructDateDomain(
                this.referenceMoment,
                searchItem,
                generatorIds
            );
            return dateFilterRange[key];
        }
        const options = searchItem.optionsParams.customOptions
            .filter((item) => generatorIds.includes(item.id))
            .map((o) => o[key]);

        return key === "domain" ? Domain.or(options) : options;
    }

    /**
     * Returns which components are displayed in the current action. Components
     * are opt-out, meaning that they will be displayed as long as a falsy
     * value is not provided. With the search panel, the view type must also
     * match the given (or default) search panel view types if the search model
     * is instanciated in a view (this doesn't apply for any other action type).
     * @private
     * @param {Object} [display={}]
     * @returns {{ controlPanel: Object | false, searchPanel: boolean, banner: boolean }}
     */
    _getDisplay(display = {}) {
        const { viewTypes } = this.searchPanelInfo;
        const { viewType } = this.env.config;
        return {
            controlPanel: "controlPanel" in display ? display.controlPanel : {},
            searchPanel:
                this.sections.size &&
                (!viewType || viewTypes.includes(viewType)) &&
                ("searchPanel" in display ? display.searchPanel : true),
        };
    }

    /**
     * Return a domain created by combinining appropriately (with an 'AND') the domains
     * coming from the active groups of type 'filter', 'dateFilter', 'favorite', and 'field'.
     * @param {Object} [params]
     * @param {boolean} [params.raw=false]
     * @param {boolean} [params.withSearchPanel=true]
     * @param {boolean} [params.withGlobal=true]
     * @returns {DomainListRepr | Domain} Domain instance if 'raw', else the evaluated list domain
     */
    _getDomain(params = {}) {
        const withSearchPanel = "withSearchPanel" in params ? params.withSearchPanel : true;
        const withGlobal = "withGlobal" in params ? params.withGlobal : true;

        const groups = this._getGroups();
        const domains = [];
        if (withGlobal) {
            domains.push(this.globalDomain);
        }
        for (const group of groups) {
            const groupActiveItemDomains = [];
            for (const activeItem of group.activeItems) {
                const domain = this._getSearchItemDomain(activeItem);
                if (domain) {
                    groupActiveItemDomains.push(domain);
                }
            }
            const groupDomain = Domain.or(groupActiveItemDomains);
            domains.push(groupDomain);
        }

        // we need to manage (optional) facets, deactivateGroup, clearQuery,...

        if (this.display.searchPanel && withSearchPanel) {
            domains.push(this._getSearchPanelDomain());
        }

        const domain = Domain.and(domains);
        return params.raw ? domain : domain.toList(this.domainEvalContext);
    }

    /**
     * Builds the human-readable facet value labels for a given active item.
     *
     * @param {Object} searchItem
     * @param {Object} activeItem
     * @returns {string[]}
     */
    _getFacetValues(searchItem, activeItem) {
        const { description } = searchItem;
        switch (searchItem.type) {
            case "field_property":
            case "field":
                return activeItem.autocompleteValues.map((v) => v.label);
            case "dateGroupBy":
                return activeItem.intervalIds.map(
                    (intervalId) =>
                        `${description}: ${
                            this._getIntervalOptionByIntervalId(intervalId).description
                        }`
                );
            case "dateFilter":
                return [
                    `${description}: ${this._getParentFilterDomain(
                        searchItem,
                        activeItem.generatorIds,
                        "description"
                    )}`,
                ];
            case "relativeFilter": {
                let label;
                if (activeItem.range) {
                    const bounds = this._getRelativeFilterBounds(searchItem, activeItem);
                    const granularity = this._getRangeGranularity(searchItem, activeItem.range);
                    label = granularity
                        ? getPeriodLabel(bounds[0], granularity)
                        : getDateBoundsLabel(...bounds);
                } else {
                    const option = this._getRelativeFilterOption(searchItem, activeItem.optionId);
                    label = getRelativeDateLabel(this.referenceMoment, option, activeItem.offset);
                }
                return [`${description}: ${label}`];
            }
            case "parentFilter":
                return this._getParentFilterDomain(
                    searchItem,
                    activeItem.generatorIds,
                    "description"
                );
            default:
                // groupBy and any other single-description facet.
                return [description];
        }
    }

    _getFacets() {
        const facets = [];
        const groups = this._getGroups();
        for (const group of groups) {
            const groupActiveItemDomains = [];
            const values = [];
            let title;
            let type;
            let tooltip;
            for (const activeItem of group.activeItems) {
                const domain = this._getSearchItemDomain(activeItem);
                if (domain) {
                    groupActiveItemDomains.push(domain);
                }
                const searchItem = this.searchItems[activeItem.searchItemId];
                tooltip = searchItem.tooltip;
                type = FACET_TYPES[searchItem.type] ?? searchItem.type;
                if (type === "field") {
                    title = searchItem.description;
                }
                values.push(...this._getFacetValues(searchItem, activeItem));
            }
            const facet = {
                groupId: group.id,
                type,
                values,
                separator: type === "groupBy" ? ">" : _t("or"),
            };
            if (type === "field") {
                facet.title = title;
            } else {
                if (type === "groupBy" && this.orderByCount) {
                    facet.icon =
                        FACET_ICONS[this.orderByCount === "Asc" ? "groupByAsc" : "groupByDesc"];
                } else {
                    facet.icon = FACET_ICONS[type];
                }
                facet.color = FACET_COLORS[type];
            }
            if (tooltip) {
                facet.tooltip = tooltip;
            }
            if (groupActiveItemDomains.length) {
                facet.domain = Domain.or(groupActiveItemDomains).toString();
            }
            facets.push(facet);
        }
        const hasAGroupByFacet = facets.some((f) => f.type === "groupBy");
        if (
            !hasAGroupByFacet &&
            !this.globalGroupBy.length &&
            this.defaultGroupBy &&
            this.env.config.viewType !== "kanban"
        ) {
            facets.unshift({
                groupId: DEFAULT_GROUPBY_ID,
                type: "groupBy",
                values: this.defaultGroupBy.map((gb) => {
                    const [fieldName, interval] = gb.split(":");
                    const { string } = this.searchViewFields[fieldName];
                    if (interval) {
                        const { description } = this._getIntervalOptionByIntervalId(interval);
                        return `${string}:${description}`;
                    }
                    return string;
                }),
                separator: ">",
                icon: FACET_ICONS.groupBy,
                color: FACET_COLORS.groupBy,
            });
        }
        return facets;
    }

    /**
     * Return the domain resulting from the combination of the autocomplete values
     * of a search item of type 'field'.
     */
    _getFieldDomain(field, autocompleteValues) {
        const domains = autocompleteValues.map(({ label, value, operator }) => {
            let domain;
            if (field.filterDomain) {
                domain = new Domain(field.filterDomain).toList({
                    self: label.trim(),
                    raw_value: value,
                });
            } else if (field.type === "field") {
                domain = [[field.fieldName, operator, value]];
            } else if (field.type === "field_property") {
                domain = [
                    field.propertyDomain,
                    [`${field.fieldName}.${field.propertyFieldDefinition.name}`, operator, value],
                ];
            }
            return new Domain(domain);
        });
        return Domain.or(domains);
    }

    /**
     * Computes and returns the domain based on the current checked
     * filters. The values of a single filter are combined using a simple
     * rule: checked values within a same group are combined with an "OR"
     * operator (this is expressed as single condition using a list) and
     * groups are combined with an "AND" operator (expressed by
     * concatenation of conditions).
     * If a filter has no group, its checked values are implicitely
     * considered as forming a group (and grouped using an "OR").
     * If excludedFilterId is provided, the filter with that id is not
     * taken into account in the domain computation.
     * @param {string} [excludedFilterId]
     * @returns {Array[]}
     */
    _getFilterDomain(excludedFilterId) {
        const domain = [];

        function addCondition(fieldName, valueMap) {
            const ids = [];
            for (const [valueId, value] of valueMap) {
                if (value.checked) {
                    ids.push(valueId);
                }
            }
            if (ids.length) {
                domain.push([fieldName, "in", ids]);
            }
        }

        for (const filter of this.filters) {
            if (filter.id === excludedFilterId) {
                continue;
            }
            const { fieldName, groups, values } = filter;
            if (groups) {
                for (const group of groups.values()) {
                    addCondition(fieldName, group.values);
                }
            } else {
                addCondition(fieldName, values);
            }
        }
        return domain;
    }

    /**
     * Return the concatenation of groupBys comming from the active filters of
     * type 'favorite' and 'groupBy'.
     * The result respects the appropriate logic: the groupBys
     * coming from an active favorite (if any) come first, then come the
     * groupBys comming from the active filters of type 'groupBy' in the order
     * defined in this.query. If no groupBys are found, one tries to
     * find some groupBys in this.globalGroupBy or this.defaultGroupBy.
     * @param {Object} [options={}]
     * @param {boolean} [options.fallbackOnDefault=true]
     * @returns {string[]}
     */
    _getGroupBy(options = {}) {
        const fallbackOnDefault = "fallbackOnDefault" in options ? options.fallbackOnDefault : true;
        const groups = this._getGroups();
        const groupBys = [];
        for (const group of groups) {
            for (const activeItem of group.activeItems) {
                const activeItemGroupBys = this._getSearchItemGroupBys(activeItem);
                if (activeItemGroupBys) {
                    groupBys.push(...activeItemGroupBys);
                }
            }
        }
        const groupBy = groupBys.length
            ? groupBys
            : this.globalGroupBy.length
            ? this.globalGroupBy.slice()
            : (fallbackOnDefault && this.defaultGroupBy?.slice()) || [];
        return typeof groupBy === "string" ? [groupBy] : groupBy;
    }

    /**
     * Returns a domain or an object of domains used to complement
     * the filter domains to accurately describe the constrains on
     * records when computing record counts associated to the filter
     * values (if a groupBy is provided). The idea is that the checked
     * values within a group should not impact the counts for the other
     * values in the same group.
     * @param {Filter} filter
     * @returns {Object<string, Array[]> | Array[] | null}
     */
    _getGroupDomain(filter) {
        const { fieldName, groups, enableCounters } = filter;
        const { type: fieldType } = this.searchViewFields[fieldName];

        if (!enableCounters || !groups) {
            return {
                many2one: [],
                many2many: {},
            }[fieldType];
        }
        let groupDomain = null;
        if (fieldType === "many2one") {
            for (const group of groups.values()) {
                const valueIds = [];
                let active = false;
                for (const [valueId, value] of group.values) {
                    const { checked } = value;
                    valueIds.push(valueId);
                    if (checked) {
                        active = true;
                    }
                }
                if (active) {
                    if (groupDomain) {
                        groupDomain = [[0, "=", 1]];
                        break;
                    } else {
                        groupDomain = [[fieldName, "in", valueIds]];
                    }
                }
            }
        } else if (fieldType === "many2many") {
            const checkedValueIds = new Map();
            groups.forEach(({ values }, groupId) => {
                values.forEach(({ checked }, valueId) => {
                    if (checked) {
                        if (!checkedValueIds.has(groupId)) {
                            checkedValueIds.set(groupId, []);
                        }
                        checkedValueIds.get(groupId).push(valueId);
                    }
                });
            });
            groupDomain = {};
            for (const [gId, ids] of checkedValueIds.entries()) {
                for (const groupId of groups.keys()) {
                    if (gId !== groupId) {
                        const key = JSON.stringify(groupId);
                        if (!groupDomain[key]) {
                            groupDomain[key] = [];
                        }
                        groupDomain[key].push([fieldName, "in", ids]);
                    }
                }
            }
        }
        return groupDomain;
    }

    /**
     * Reconstruct the (active) groups from the query elements.
     * @returns {Object[]}
     */
    _getGroups() {
        const preGroups = [];
        for (const queryElem of this.query) {
            const { searchItemId } = queryElem;
            const searchItem = this.searchItems[searchItemId];
            if (this.#isHidden(searchItem)) {
                continue;
            }
            const { groupId } = searchItem;
            let preGroup = preGroups.find((group) => group.id === groupId);
            if (!preGroup) {
                preGroup = { id: groupId, queryElements: [] };
                preGroups.push(preGroup);
            }
            preGroup.queryElements.push(queryElem);
        }
        const groups = [];
        for (const preGroup of preGroups) {
            const { queryElements, id } = preGroup;
            const activeItems = [];
            for (const queryElem of queryElements) {
                const { searchItemId } = queryElem;
                let activeItem = activeItems.find(({ searchItemId: id }) => id === searchItemId);
                if ("generatorId" in queryElem) {
                    if (!activeItem) {
                        activeItem = { searchItemId, generatorIds: [] };
                        activeItems.push(activeItem);
                    }
                    activeItem.generatorIds.push(queryElem.generatorId);
                } else if ("intervalId" in queryElem) {
                    if (!activeItem) {
                        activeItem = { searchItemId, intervalIds: [] };
                        activeItems.push(activeItem);
                    }
                    activeItem.intervalIds.push(queryElem.intervalId);
                } else if ("autocompleteValue" in queryElem) {
                    if (!activeItem) {
                        activeItem = { searchItemId, autocompleteValues: [] };
                        activeItems.push(activeItem);
                    }
                    activeItem.autocompleteValues.push(queryElem.autocompleteValue);
                } else if ("optionId" in queryElem || "range" in queryElem) {
                    if (!activeItem) {
                        const { optionId, offset = 0, range } = queryElem;
                        activeItem = { searchItemId, optionId, offset, range };
                        activeItems.push(activeItem);
                    }
                } else {
                    if (!activeItem) {
                        activeItem = { searchItemId };
                        activeItems.push(activeItem);
                    }
                }
            }
            for (const activeItem of activeItems) {
                if ("intervalIds" in activeItem) {
                    activeItem.intervalIds.sort(
                        (g1, g2) => this._rankInterval(g1) - this._rankInterval(g2)
                    );
                }
            }
            groups.push({ id, activeItems });
        }
        return groups;
    }

    /**
     * Date search items are kept in the query of views that hide them, so that
     * they apply again once the user switches to another view.
     */
    #isHidden(searchItem) {
        return this.hideDateSearchItems && DATE_SEARCH_ITEM_TYPES.includes(searchItem.type);
    }

    #clearVisibleQuery() {
        this._filterQuery((item) => this.#isHidden(this.searchItems[item.searchItemId]));
    }

    _getIntervalOptions(searchItem) {
        return this.intervalOptions;
    }

    _getIntervalOptionByIntervalId(intervalId) {
        return INTERVAL_OPTIONS[intervalId];
    }

    _rankInterval(intervalOptionId) {
        return rankInterval(intervalOptionId);
    }
    /**
     *
     * @private
     * @param {Object} [params={}]
     * @returns {{ preFavorite: Object, irFilter: Object }}
     */
    _getIrFilterDescription(params = {}) {
        const { description, isDefault, isShared, embeddedActionId } = params;
        const fns = this.env.__getContext__.callbacks;
        const localContext = Object.assign({}, ...fns.map((fn) => fn()));
        const gs = this.env.__getOrderBy__.callbacks;
        let localOrderBy;
        if (gs.length) {
            localOrderBy = gs.flatMap((g) => g());
        }
        const context = makeContext([this._getContext(), localContext]);
        const userContext = user.context;
        for (const key in context) {
            if (key in userContext || /^search(panel)?_default_/.test(key)) {
                // clean search defaults and user context keys
                delete context[key];
            }
        }
        const domain = this._getDomain({ raw: true, withGlobal: false }).toString();
        const groupBys = this._getGroupBy();
        const orderBy = localOrderBy || this._getOrderBy();
        const userIds = isShared ? [] : [user.userId];

        const preFavorite = {
            description,
            isDefault,
            domain,
            context,
            groupBys,
            orderBy,
            userIds,
        };
        const irFilter = {
            name: description,
            action_id: this.env.config.actionId,
            model_id: this.resModel,
            domain,
            embedded_action_id: embeddedActionId,
            embedded_parent_res_id: this.globalContext.active_id || false,
            is_default: isDefault,
            sort: JSON.stringify(orderBy.map((o) => `${o.name}${o.asc === false ? " desc" : ""}`)),
            user_ids: userIds,
            context: { group_by: groupBys, ...context },
        };

        return { preFavorite, irFilter };
    }

    /**
     * @returns {OrderTerm[]}
     */
    _getOrderBy() {
        const groups = this._getGroups();
        const orderBy = [];
        if (this.groupBy.length && this.orderByCount) {
            orderBy.push({ name: "__count", asc: this.orderByCount === "Asc" });
        }
        for (const group of groups) {
            for (const activeItem of group.activeItems) {
                const { searchItemId } = activeItem;
                const searchItem = this.searchItems[searchItemId];
                if (searchItem.type === "favorite") {
                    orderBy.push(...searchItem.orderBy);
                }
            }
        }
        return orderBy.length ? orderBy : this.globalOrderBy;
    }

    /**
     * Return the context of the provided (active) filter.
     */
    _getSearchItemContext(activeItem) {
        const { searchItemId } = activeItem;
        const searchItem = this.searchItems[searchItemId];
        switch (searchItem.type) {
            case "field": {
                // for <field> nodes, a dynamic context (like context="{'field1': self}")
                // should set {'field1': [value1, value2]} in the context
                let context = {};
                if (searchItem.context) {
                    const self = activeItem.autocompleteValues.map(
                        (autocompleValue) => autocompleValue.value
                    );
                    context = evaluateExpr(searchItem.context, { self });
                    if (typeof context !== "object") {
                        throw new Error(
                            _t("Failed to evaluate the context: %(context)s.", {
                                context: searchItem.context,
                            })
                        );
                    }
                }
                // the following code aims to remodel this:
                // https://github.com/odoo/odoo/blob/12.0/addons/web/static/src/js/views/search/search_inputs.js#L498
                // this is required for the helpdesk tour to pass
                // this seems weird to only do that for m2o fields, but a test fails if
                // we do it for other fields (my guess being that the test should simply
                // be adapted)
                if (searchItem.isDefault && searchItem.fieldType === "many2one") {
                    context[`default_${searchItem.fieldName}`] =
                        searchItem.defaultAutocompleteValue.value;
                }
                return context;
            }
            case "favorite":
            case "filter": {
                //Return a deep copy of the filter/favorite to avoid the view to modify the context
                return makeContext([searchItem.context && deepCopy(searchItem.context)]);
            }
            default: {
                return null;
            }
        }
    }

    /**
     * Return the domain of the provided filter.
     */
    _getSearchItemDomain(activeItem) {
        const { searchItemId } = activeItem;
        const searchItem = this.searchItems[searchItemId];
        switch (searchItem.type) {
            case "field_property":
            case "field": {
                return this._getFieldDomain(searchItem, activeItem.autocompleteValues);
            }
            case "dateFilter":
            case "parentFilter": {
                return this._getParentFilterDomain(searchItem, activeItem.generatorIds);
            }
            case "relativeFilter": {
                return this._getRelativeFilterDomain(searchItem, activeItem);
            }
            case "filter":
            case "favorite": {
                return searchItem.domain;
            }
            default: {
                return null;
            }
        }
    }

    _getRelativeFilterDomain(searchItem, activeItem) {
        if (activeItem.range) {
            const bounds = this._getRelativeFilterBounds(searchItem, activeItem);
            return constructDateBoundsDomain(searchItem, ...bounds);
        }
        const option = this._getRelativeFilterOption(searchItem, activeItem.optionId);
        return constructRelativeDateDomain(searchItem, option, activeItem.offset);
    }

    /**
     * @param {Object} searchItem a search item of type "relativeFilter"
     * @param {Object} activeItem
     * @returns {[DateTime, DateTime]}
     */
    _getRelativeFilterBounds(searchItem, { optionId, offset = 0, range }) {
        if (range) {
            const [start, end] = range.map((day) => deserializeDate(day));
            return [start, end.endOf("day")];
        }
        const { granularity } = this._getRelativeFilterOption(searchItem, optionId);
        return getPeriodBounds(this.referenceMoment.plus({ [granularity]: offset }), granularity);
    }

    /**
     * @param {Object} searchItem a search item of type "relativeFilter"
     * @param {[string, string]} range first and last days of a fixed period
     * @returns {string | undefined} the granularity of the option one period of
     *  which is exactly the given range, by which it is then labelled and shifted
     */
    _getRangeGranularity(searchItem, range) {
        const [start, end] = range.map((day) => deserializeDate(day));
        return searchItem.options.find(({ granularity }) => {
            const bounds = getPeriodBounds(start, granularity);
            return bounds[0].hasSame(start, "day") && bounds[1].hasSame(end, "day");
        })?.granularity;
    }

    /**
     * Replaces the query element of the relative filter active in the given
     * group by one set to the given period.
     * @param {number} groupId
     * @param {{ optionId: string, offset: number } | { range: [string, string] }} period
     */
    _setRelativeFilterPeriod(groupId, period) {
        const queryElem = this._getGroupQueryElem(groupId);
        const index = this.query.indexOf(queryElem);
        this.query[index] = { searchItemId: queryElem.searchItemId, ...period };
        this._notify();
    }

    _getGroupQueryElem(groupId) {
        const queryElem = this.query.find(
            (q) => this.searchItems[q.searchItemId].groupId === groupId
        );
        if (!queryElem) {
            throw new Error(`no active search item in group ${groupId}`);
        }
        return queryElem;
    }

    /**
     * @param {number} groupId
     * @param {string} domain
     * @returns {[string, string] | null} the first and last days of the given
     *  domain if the group is the one of a relative filter and the domain filters
     *  its field on whole days
     */
    _getRelativeFilterRange(groupId, domain) {
        const { searchItemId } = this._getGroupQueryElem(groupId);
        const searchItem = this.searchItems[searchItemId];
        if (searchItem.type !== "relativeFilter") {
            return null;
        }
        const parsedDomain = new Domain(domain);
        const conditions = parsedDomain.toList(this.domainEvalContext);
        const getBound = (operator) =>
            conditions.find((c) => c[0] === searchItem.fieldName && c[1] === operator)?.[2];
        const deserialize = searchItem.fieldType === "date" ? deserializeDate : deserializeDateTime;
        const [start, end] = [getBound(">="), getBound("<=")].map(
            (bound) => typeof bound === "string" && deserialize(bound)
        );
        if (!start?.isValid || !end?.isValid || start > end) {
            return null;
        }
        const bounds = [start.startOf("day"), end.endOf("day")];
        if (
            constructDateBoundsDomain(searchItem, ...bounds).toString() !== parsedDomain.toString()
        ) {
            return null;
        }
        return [serializeDate(start), serializeDate(end)];
    }

    /**
     * @param {Object} searchItem a search item of type "relativeFilter"
     * @param {string} optionId
     * @returns {Object} the option of searchItem with the given id
     */
    _getRelativeFilterOption(searchItem, optionId) {
        const option = searchItem.options.find((o) => o.id === optionId);
        if (!option) {
            throw new Error(`unknown option "${optionId}" on field "${searchItem.fieldName}"`);
        }
        return option;
    }

    _getSearchItemGroupBys(activeItem) {
        const { searchItemId } = activeItem;
        const searchItem = this.searchItems[searchItemId];
        switch (searchItem.type) {
            case "dateGroupBy": {
                const { fieldName } = searchItem;
                return activeItem.intervalIds.map((intervalId) => `${fieldName}:${intervalId}`);
            }
            case "groupBy": {
                return [searchItem.fieldName];
            }
            case "favorite": {
                return searchItem.groupBys;
            }
            default: {
                return null;
            }
        }
    }

    /**
     * Starting from a date filter id, returns the array of option ids currently selected
     * for the corresponding date filter.
     */
    _getSelectedGeneratorIds(dateFilterId) {
        const selectedOptionIds = [];
        for (const queryElem of this.query) {
            if (queryElem.searchItemId === dateFilterId && "generatorId" in queryElem) {
                selectedOptionIds.push(queryElem.generatorId);
            }
        }
        return selectedOptionIds;
    }

    /**
     * @returns {Domain}
     */
    _getSearchPanelDomain() {
        return Domain.and([this._getCategoryDomain(), this._getFilterDomain()]);
    }

    /**
     * @param {Object} state
     */
    _importState(state) {
        execute(arraytoMap, state, this);
    }

    /**
     * @param {Object} irFilter
     */
    _irFilterToFavorite(irFilter) {
        const userIds = irFilter.user_ids;
        const groupNumber = userIds.length === 1 ? FAVORITE_PRIVATE_GROUP : FAVORITE_SHARED_GROUP;
        let context;
        let isInvalid = false;
        try {
            context = evaluateExpr(irFilter.context, user.context);
        } catch {
            context = {};
            isInvalid = true;
        }
        let groupBys = [];
        if (context.group_by) {
            groupBys = context.group_by;
            delete context.group_by;
        }
        let sort;
        try {
            sort = JSON.parse(irFilter.sort);
        } catch {
            isInvalid = true;
            sort = [];
        }
        const orderBy = sort.map((order) => {
            let fieldName;
            let asc;
            const sqlNotation = order.split(" ");
            if (sqlNotation.length > 1) {
                // regex: \fieldName (asc|desc)?\
                fieldName = sqlNotation[0];
                asc = sqlNotation[1] === "asc";
            } else {
                // legacy notation -- regex: \-?fieldName\
                fieldName = order[0] === "-" ? order.slice(1) : order;
                asc = order[0] === "-" ? false : true;
            }
            return {
                asc: asc,
                name: fieldName,
            };
        });
        const favorite = {
            context,
            description: irFilter.name,
            domain: irFilter.domain,
            groupBys,
            groupNumber,
            orderBy,
            removable: true,
            serverSideId: irFilter.id,
            type: "favorite",
            userIds,
            isInvalid,
        };
        if (irFilter.is_default && !isInvalid) {
            favorite.isDefault = irFilter.is_default;
        }
        return favorite;
    }

    async _notify() {
        if (this.blockNotification) {
            return;
        }

        this._reset();

        await this._reloadSections();

        this.trigger("update");
    }

    /**
     * Reconciliate the search items with the ir.filters.
     * @private
     */
    _reconciliateFavorites() {
        const irFilters = this.irFilters || [];
        const mapping = Object.fromEntries(irFilters.map((i) => [i.id, i]));
        for (const item of Object.values(this.searchItems)) {
            if (item.type !== "favorite") {
                continue;
            }
            const irFilter = mapping[item.serverSideId];
            if (irFilter) {
                Object.assign(item, this._irFilterToFavorite(irFilter));
                delete mapping[item.serverSideId];
            } else {
                const queryIndex = this.query.findIndex((q) => q.searchItemId === item.id);
                if (queryIndex !== -1) {
                    this.query.splice(queryIndex, 1);
                }
                delete this.searchItems[item.id];
            }
        }
        this._createGroupOfFavorites(Object.values(mapping));
    }

    /**
     * Updates the search domain and reloads sections if:
     * - the current search domain is different from the previous, or...
     * - a `shouldReload` flag has been set to true on the searchPanelInfo.
     * The latter means that the search domain has been modified while the
     * search panel was not displayed (and thus not reloaded) and the reload
     * should occur as soon as the search panel is visible again.
     * @private
     * @returns {Promise<void>}
     */
    async _reloadSections() {
        this.blockNotification = true;

        // Check whether the search domain changed
        const searchDomain = this._getDomain({ withSearchPanel: false });
        const searchDomainChanged =
            this.searchPanelInfo.shouldReload ||
            JSON.stringify(this.searchDomain) !== JSON.stringify(searchDomain);
        this.searchDomain = searchDomain;

        // Check whether categories/filters will force a reload of the sections
        const toFetch = (section) =>
            section.enableCounters || (searchDomainChanged && !section.expand);
        const categoriesToFetch = this.categories.filter(toFetch);
        const filtersToFetch = this.filters.filter(toFetch);

        if (searchDomainChanged || Boolean(categoriesToFetch.length + filtersToFetch.length)) {
            if (this.display.searchPanel) {
                this.sectionsPromise = this._fetchSections(categoriesToFetch, filtersToFetch);
                if (this._shouldWaitForData(searchDomainChanged)) {
                    await this.sectionsPromise;
                }
            }
            // If no current search panel: will try to reload on next model update
            this.searchPanelInfo.shouldReload = !this.display.searchPanel;
        }

        this.blockNotification = false;
    }

    /**
     * Loads the values of all sections of an imported state, which only holds
     * the selection. The values are expected to be in the rpc cache, written
     * by the load that produced the state.
     */
    async _restoreSections() {
        if (!this.display.searchPanel) {
            return this._reloadSections();
        }
        this.blockNotification = true;
        this.searchDomain = this._getDomain({ withSearchPanel: false });
        this.sectionsPromise = this._fetchSections(this.categories, this.filters, "once");
        await this.sectionsPromise;
        this.blockNotification = false;
    }

    _reset() {
        this._context = null;
        this._domain = null;
        this._orderBy = null;
    }

    /**
     * Returns whether the query informations should be considered as ready
     * before or after having (re-)fetched the sections data.
     * @param {boolean} searchDomainChanged
     * @returns {boolean}
     */
    _shouldWaitForData(searchDomainChanged) {
        if (this.categories.length && this.filters.some((filter) => filter.domain !== "[]")) {
            // Selected category value might affect the filter values
            return true;
        }
        if (!this.searchDomain.length) {
            // No search domain -> no need to check for expand
            return false;
        }
        return [...this.sections.values()].some(
            (section) => !section.expand && searchDomainChanged
        );
    }

    _toggleGroupBys(groupBys) {
        for (const raw of groupBys) {
            const [field, interval] = raw.split(":"); // eg. grouping on "dateorder:quarter"
            const found = Object.values(this.searchItems).find(
                (f) => ["groupBy", "dateGroupBy"].includes(f.type) && f.fieldName === field
            );
            if (found) {
                if (interval) {
                    this.toggleDateGroupBy(found.id, interval);
                } else {
                    this.toggleSearchItem(found.id);
                }
            } else {
                this.createNewGroupBy(field, { interval });
            }
        }
    }

    /**
     * Legacy compatibility: the imported state of a legacy search panel model
     * extension doesn't include the arch information, i.e. the class name and
     * view types. We have to extract those if they are not given.
     * @param {Object} searchViewDescription
     * @param {Object} searchViewFields
     */
    __legacyParseSearchPanelArchAnyway(searchViewDescription, searchViewFields) {
        if (this.searchPanelInfo) {
            return;
        }

        const parser = new SearchArchParser(searchViewDescription, searchViewFields);
        const { searchPanelInfo } = parser.parse();

        this.searchPanelInfo = { ...searchPanelInfo, loaded: false, shouldReload: false };
    }
}
