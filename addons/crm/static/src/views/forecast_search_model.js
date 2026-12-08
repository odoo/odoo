import { signal } from "@odoo/owl";
import { CrmSearchModel } from "@crm/views/crm_search_model";
import { Domain } from "@web/core/domain";
import { makeContext } from "@web/core/context";
import {
    serializeDate,
    serializeDateTime,
} from "@web/core/l10n/dates";

/**
 * This is the conversion of ForecastModelExtension. See there for more
 * explanations of what is done here.
 */

export class ForecastSearchModel extends CrmSearchModel {
    /**
     * The forecast start imported from another view, kept until the search
     * changes so that switching view keeps the same start.
     */
    importedForecastStart = signal(null);

    /**
     * @override
     */
    exportState() {
        const state = super.exportState();
        const forecastField = this.globalContext().forecast_field;
        state.forecast = {
            forecastStart: forecastField ? this._getForecastStart(forecastField) : null,
        };
        return state;
    }

    /**
     * @override
     */
    _getSearchItemDomain(activeItem) {
        let domain = super._getSearchItemDomain(activeItem);
        const { searchItemId } = activeItem;
        const searchItem = this.searchItems[searchItemId];
        const context = makeContext([searchItem.context || {}]);
        if (context.forecast_filter) {
            const forecastField = this.globalContext().forecast_field;
            const forecastStart = this._getForecastStart(forecastField);
            const forecastDomain = [
                "|",
                [forecastField, "=", false],
                [forecastField, ">=", forecastStart],
            ];
            domain = Domain.and([domain, forecastDomain]);
        }
        return domain;
    }

    /**
     * @protected
     * @param {string} forecastField
     * @returns {string}
     */
    _getForecastStart(forecastField) {
        const importedForecastStart = this.importedForecastStart();
        if (importedForecastStart) {
            return importedForecastStart;
        }
        const { type } = this.searchViewFields[forecastField];
        const groupBy = this.groupBy;
        const firstForecastGroupBy = groupBy.find((gb) => gb.includes(forecastField));
        let granularity = "month";
        if (firstForecastGroupBy) {
            granularity = firstForecastGroupBy.split(":")[1] || "month";
        } else if (groupBy.length) {
            granularity = "day";
        }
        const startDateTime = luxon.DateTime.now().startOf(granularity);
        return type === "datetime" ? serializeDateTime(startDateTime) : serializeDate(startDateTime);
    }

    /**
     * @override
     */
    _importState(state) {
        super._importState(...arguments);
        if (state.forecast) {
            this.importedForecastStart.set(state.forecast.forecastStart);
        }
    }

    /**
     * @override
     */
    reload() {
        this.importedForecastStart.set(null);
        return super.reload(...arguments);
    }

    /**
     * @override
     */
    _notify() {
        if (!this.blockNotification) {
            this.importedForecastStart.set(null);
        }
        return super._notify(...arguments);
    }
}
