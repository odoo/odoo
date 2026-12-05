import { _t } from "@web/core/l10n/translation";
import { Pager } from "@web/core/pager/pager";
import { registry } from "@web/core/registry";
import { getGroupBy } from "@web/search/utils/group_by";
import { GraphModel } from "@web/views/graph/graph_model";
import { GraphRenderer } from "@web/views/graph/graph_renderer";
import { graphView } from "@web/views/graph/graph_view";

export const FREQUENCY_SELECTION = {
    month: _t("Every Month"),
    two_weeks: _t("Every Two Weeks"),
    week: _t("Every Week"),
};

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
        // Only make the server recompute the lines if one of those changes (changed through dropdown/pager buttons in the view)
        if (!("frequency" in params || "employeeOffset" in params || "employeeLimit" in params)) {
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
                time_off_forecast_frequency: metaData.frequency,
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

    getScaleOptions() {
        const scaleOptions = super.getScaleOptions();
        if ("y" in scaleOptions) {
            // Show the measure (Remaining Hours, Allocated Hours or Taken Hours) on the y axis
            scaleOptions.y.title.display = true;
        }
        return scaleOptions;
    }

    onFrequencySelected(frequency) {
        this.model.updateMetaData({ frequency });
    }

    async onEmployeePagerUpdate({ offset, limit }) {
        await this.model.updateMetaData({ employeeOffset: offset, employeeLimit: limit });
    }
}

registry.category("views").add("hr_leave_balance_forecast_graph", {
    ...graphView,
    // Add filter search option => the "window" of the forecast (the next 3 months, 6 months, ...)
    searchMenuTypes: ["filter"],
    Model: HrLeaveBalanceForecastGraphModel,
    Renderer: HrLeaveBalanceForecastGraphRenderer,
    // Only keep the measure selection of the default buttons (no pie chart, bar chart, stacked switch, ...),
    // Add the frequency dropdown button, and the employee pager
    buttonTemplate: "hr_holidays.HrLeaveBalanceForecastGraphView.Buttons",
});
