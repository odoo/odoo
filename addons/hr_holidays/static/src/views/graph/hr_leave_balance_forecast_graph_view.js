import { _t } from "@web/core/l10n/translation";
import { Pager } from "@web/core/pager/pager";
import { registry } from "@web/core/registry";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { getGroupBy } from "@web/search/utils/group_by";
import { GraphController } from "@web/views/graph/graph_controller";
import { GraphModel } from "@web/views/graph/graph_model";
import { GraphRenderer } from "@web/views/graph/graph_renderer";
import { graphView } from "@web/views/graph/graph_view";

export const FREQUENCY_SELECTION = {
    month: _t("Every Month"),
    two_weeks: _t("Every Two Weeks"),
    week: _t("Every Week"),
};

// Number of months of the forecast
export const MONTHS_SELECTION = {
    3: _t("Next 3 Months"),
    6: _t("Next 6 Months"),
    12: _t("Next 12 Months"),
    24: _t("Next 24 Months"),
};
export const DEFAULT_MONTHS = 12;

// Number of employees displayed at once
export const EMPLOYEE_LIMIT = 5;

export class HrLeaveBalanceForecastGraphModel extends GraphModel {
    async load(searchParams) {
        // Go back to the first page when the search changes
        if (
            this.searchParams &&
            JSON.stringify(searchParams.domain) !== JSON.stringify(this.searchParams.domain)
        ) {
            this.metaData = { ...this.metaData, employeeOffset: 0 };
        }
        return super.load(searchParams);
    }

    async updateMetaData(params) {
        // Only make the server recompute the lines if one of those changed (through dropdown/pager buttons in the view)
        if (
            !(
                "frequency" in params ||
                "months" in params ||
                "employeeOffset" in params ||
                "employeeLimit" in params
            )
        ) {
            return super.updateMetaData(params);
        }
        await this.race.getCurrentProm();
        await this._fetchDataPoints(this._buildMetaData(params));
        this.notify();
    }

    _buildMetaData(params) {
        const metaData = super._buildMetaData(params);

        // Remove "Count" option from the measures dropdown (Allocated Hours, Remaining Hours)
        delete metaData.measures.__count;

        metaData.frequency ||= "month";
        metaData.months ||= DEFAULT_MONTHS;
        metaData.employeeOffset ||= 0;
        metaData.employeeLimit ||= EMPLOYEE_LIMIT;
        // Group dates by month or by day depending on the selected frequency
        const interval = metaData.frequency === "month" ? "month" : "day";
        metaData.groupBy = metaData.groupBy.map((groupBy) =>
            groupBy.fieldName === "date" ? getGroupBy(`date:${interval}`, metaData.fields) : groupBy
        );
        return metaData;
    }

    async _loadDataPoints(metaData) {
        this.searchParams = {
            ...this.searchParams,
            context: {
                ...this.searchParams.context,
                // The other days must not be filled with zeros
                fill_temporal: false,
                // HACK: pass "search data" to the server using the context
                // Graph records will then be generated right before 'formatted_read_group' is run
                time_off_forecast_frequency: metaData.frequency,
                time_off_forecast_months: metaData.months,
                time_off_forecast_offset: metaData.employeeOffset,
                time_off_forecast_limit: metaData.employeeLimit,
            },
        };
        const [result, employeeCount] = await Promise.all([
            super._loadDataPoints(metaData),
            this.orm.call(metaData.resModel, "get_searched_employee_count", [metaData.domain], {
                context: this.searchParams.context,
            }),
        ]);
        metaData.employeeCount = employeeCount;
        return result;
    }
}

export class HrLeaveBalanceForecastGraphRenderer extends GraphRenderer {
    static components = { ...GraphRenderer.components, Pager };

    get frequencySelection() {
        return FREQUENCY_SELECTION;
    }

    get monthsSelection() {
        return MONTHS_SELECTION;
    }

    getScaleOptions() {
        const scaleOptions = super.getScaleOptions();
        if ("y" in scaleOptions) {
            // Show the measure (Remaining Hours, Allocated Hours) on the y axis
            scaleOptions.y.title.display = true;
        }
        return scaleOptions;
    }

    onFrequencySelected(frequency) {
        this.model.updateMetaData({ frequency });
    }

    onMonthsSelected(months) {
        this.model.updateMetaData({ months: Number(months) });
    }

    async onEmployeePagerUpdate({ offset, limit }) {
        await this.model.updateMetaData({ employeeOffset: offset, employeeLimit: limit });
    }
}

export class HrLeaveBalanceForecastSearchBar extends SearchBar {
    async computeState(options = {}) {
        await super.computeState(options);
        // Only the searches on the employee and on the time type are supported by the server
        const customFilterIndex = this.items.findIndex((item) => item.isAddCustomFilterButton);
        if (customFilterIndex !== -1) {
            this.items.splice(customFilterIndex, 1);
        }
    }

    onFacetLabelClick(_facet) {
        // Don't open the custom filter dialog: its conditions (e.g. "and" between several employees, other
        // fields, ...) are not supported by the server, which only reads the searched employees and time types
    }
}

export class HrLeaveBalanceForecastGraphController extends GraphController {
    static components = {
        ...GraphController.components,
        SearchBar: HrLeaveBalanceForecastSearchBar,
    };
}

registry.category("views").add("hr_leave_balance_forecast_graph", {
    ...graphView,
    // No filters, group by nor favorites: only the search on the employee and on the time type
    // (the number of months is chosen with a dropdown button instead)
    searchMenuTypes: [],
    Controller: HrLeaveBalanceForecastGraphController,
    Model: HrLeaveBalanceForecastGraphModel,
    Renderer: HrLeaveBalanceForecastGraphRenderer,
    // Only keep the measure selection of the default buttons (no pie chart, bar chart, stacked switch, ...),
    // Add the months and frequency dropdown buttons, and the employee pager
    buttonTemplate: "hr_holidays.HrLeaveBalanceForecastGraphView.Buttons",
});
