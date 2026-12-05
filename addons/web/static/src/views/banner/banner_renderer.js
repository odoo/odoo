import { Component, proxy, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Domain } from "@web/core/domain";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { useBus, useService } from "@web/core/utils/hooks";
import { formatCurrency } from "@web/core/currency";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { getBasicEvalContext } from "@web/model/relational_model/utils";
import { formatFloatTime, formatInteger, formatMonetary } from "@web/views/fields/formatters";
import { formatFloat } from "@web/core/utils/numbers";
import { BannerCompiler } from "@web/views/banner/banner_compiler";
import { BannerWidget } from "@web/views/banner/banner_widget";
import { ViewButton } from "@web/views/view_button/view_button";
import { useViewButtons } from "@web/views/view_button/view_button_hook";
import { useViewCompiler } from "@web/views/view_compiler";

export class BannerRenderer extends Component {
    static template = "web.BannerRenderer";
    static components = { BannerWidget, ViewButton };
    props = useProps({
        archInfo: t.object(),
        data: t.or([t.object(), t.array()]),
        model: t.object().optional(),
        params: t.object(),
        reload: t.function(),
    });

    rootRef = signal.ref();

    setup() {
        this.bannerArchInfo = this.props.archInfo;
        this.action = useService("action");
        this.ui = usePlugin(UIPlugin);
        this.debugMode = usePlugin(DebugModePlugin);
        const templates = useViewCompiler(
            BannerCompiler,
            { banner: this.bannerArchInfo.xmlDoc },
            { recordExpr: "__comp__.bannerRecord" }
        );
        this.bannerTemplate = templates.banner;
        this.evaluateBooleanExpr = evaluateBooleanExpr;

        this.state = proxy({ activeFilters: this.getActiveFilters(), local: {} });
        useBus(this.env.searchModel, "update", () => {
            this.state.activeFilters = this.getActiveFilters();
        });

        useViewButtons(this.rootRef, { reload: () => this.props.reload() });
    }

    /**
     * Fake "record" given to the ViewButtons of the banner, and used to
     * evaluate `invisible` attributes: there is no record, only the action
     * context and the data of the banner.
     */
    get bannerRecord() {
        const context = this.env.searchModel.context;
        const evalContext = { ...getBasicEvalContext({ context }), data: this.props.data };
        return {
            context,
            evalContext,
            evalContextWithVirtualIds: evalContext,
            resIds: [],
            resModel: this.env.searchModel.resModel,
        };
    }

    get renderingContext() {
        return {
            context: this.bannerRecord.context,
            data: this.props.data,
            model: this.props.model,
            isActive: (filters) => this.isActive(filters),
            params: this.props.params,
            state: this.state.local,
            isSmall: this.ui.isSmall(),
            debug: this.debugMode.isActive(),
            isFilterActive: (name) => this.isFilterActive(name),
            hasFilter: (name) =>
                Object.values(this.env.searchModel.searchItems).some((item) => item.name === name),
            formatCurrency,
            formatFloat,
            formatFloatTime,
            formatInteger,
            formatMonetary: (value, currencyId) => formatMonetary(value, { currencyId }),
            __comp__: Object.assign(Object.create(this), { this: this }),
        };
    }

    getActiveFilters() {
        return this.env.searchModel
            .getSearchItems((item) => item.isActive && item.type === "filter")
            .map((item) => item.name);
    }

    isFilterActive(name) {
        return this.state.activeFilters.includes(name);
    }

    isActive(filters) {
        const names = filters.split(",");
        const { activeFilters } = this.state;
        return (
            activeFilters.length === names.length && names.every((n) => activeFilters.includes(n))
        );
    }

    onToggle(key) {
        this.state.local[key] = !this.state.local[key];
    }

    /**
     * @param {string|number|Object} actionRequest
     */
    onDoAction(actionRequest, newWindow) {
        return this.action.doAction(actionRequest, {
            newWindow,
            onClose: () => this.props.reload(),
        });
    }

    /**
     * @param {Object} options
     * @param {string} options.filters comma-separated names of search filters
     * @param {boolean} [options.clear]
     * @param {string} [options.exclusive]
     * @param {string} [options.reset]
     */
    onFilterClick({ filters, clear, exclusive, reset }) {
        const names = filters.split(",");
        if (reset && this.isActive(filters)) {
            this.toggleFilters(reset.split(","), { clear: true });
        } else {
            this.toggleFilters(names, { clear, exclusive });
        }
    }

    /**
     * Toggle the search items named `names` (invisible filters included).
     *
     * @param {string[]} names
     * @param {Object} [options]
     * @param {boolean} [options.clear=false] clear the whole query first
     * @param {string} [options.exclusive] deactivate first the active filters
     *   whose domain has a condition on this field
     */
    toggleFilters(names, { clear = false, exclusive } = {}) {
        const searchModel = this.env.searchModel;
        const searchItems = searchModel.getSearchItems((item) => names.includes(item.name));
        searchModel.blockNotification = true;
        if (clear) {
            searchModel.clearQuery();
        } else if (exclusive) {
            const exclusiveIds = searchModel.query
                .map((queryElem) => queryElem.searchItemId)
                .filter((id) => {
                    const { domain } = searchModel.searchItems[id];
                    if (!domain) {
                        return false;
                    }
                    try {
                        return new Domain(domain).toList().some((cond) => cond[0] === exclusive);
                    } catch {
                        return false;
                    }
                });
            for (const id of exclusiveIds) {
                searchModel.toggleSearchItem(id);
            }
        }
        for (const item of searchItems) {
            searchModel.toggleSearchItem(item.id);
        }
        searchModel.blockNotification = false;
        searchModel._notify();
    }
}
