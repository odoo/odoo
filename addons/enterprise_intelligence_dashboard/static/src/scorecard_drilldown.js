/** @odoo-module **/

// The native menu extension installs ScorecardChart.onClick and its action
// service. Import explicitly so this patch always wraps that implementation.
import "@spreadsheet/chart/odoo_menu/figure_component";
import { OdooCorePlugin } from "@spreadsheet/plugins";
import { components, registries } from "@odoo/o-spreadsheet";
import { patch } from "@web/core/utils/patch";

/** Preserve this addon's chart-to-source metadata through native serialization. */
export class EidScorecardCorePlugin extends OdooCorePlugin {
    static getters = ["getEidScorecardPivot", "getEidPresentation"];

    constructor(config) {
        super(config);
        this.eidScorecardPivots = {};
        this.eidPresentation = null;
    }

    import(data) {
        this.eidScorecardPivots = { ...(data.eidScorecardPivots || {}) };
        this.eidPresentation = data.eidPresentation || null;
    }

    export(data) {
        if (Object.keys(this.eidScorecardPivots).length) {
            data.eidScorecardPivots = { ...this.eidScorecardPivots };
        }
        if (this.eidPresentation) data.eidPresentation = this.eidPresentation;
    }

    getEidScorecardPivot(chartId) {
        return this.eidScorecardPivots[chartId];
    }

    getEidPresentation() { return this.eidPresentation; }
}

registries.corePluginRegistry.add("EidScorecardCorePlugin", EidScorecardCorePlugin);

patch(components.ScorecardChart.prototype, {
    get hasOdooMenu() {
        return Boolean(this.env.model.getters.getEidScorecardPivot?.(this.props.chartId)) ||
            super.hasOdooMenu;
    },

    async onClick() {
        const model = this.env.model;
        const pivotId = model.getters.getEidScorecardPivot?.(this.props.chartId);
        if (!pivotId || !this.env.isDashboard()) {
            return super.onClick(...arguments);
        }
        const pivot = model.getters.getPivot(pivotId);
        await pivot.load();
        const definition = model.getters.getPivotCoreDefinition(pivotId);
        // Same native method used by SEE_RECORDS_PIVOT: the loaded grand-total
        // domain includes the source domain, current company and global filters.
        const domain = pivot.getPivotCellDomain([]);
        if (!domain) {
            return;
        }
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            name: this.title,
            res_model: definition.model,
            views: [[false, "list"], [false, "form"]],
            target: "current",
            domain,
            context: definition.context || {},
        });
    },
});
