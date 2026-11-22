import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";

const FIELDS = [
    'unit_amount', 'effective_hours', 'allocated_hours', 'remaining_hours', 'total_hours_spent', 'subtask_effective_hours',
    'overtime', 'number_hours', 'difference', 'timesheet_unit_amount'
];

export function patchGraphModel(Model) {
    patch(Model.prototype, {
        /**
        * Override _loadDataPoints to take into account the analytic line uom.
        * @override
        */
        async _loadDataPoints() {
            const [dataPoints, graphCurrencies] = await super._loadDataPoints(...arguments);
            const factor = user.activeCompany.timesheet_uom_factor || 1;
            if (factor !== 1) {
                // recalculate the Duration values according to the timesheet_uom_factor
                for (const dataPt of dataPoints) {
                    if (FIELDS.includes(dataPt.measure)) {
                        dataPt.value *= factor;
                    }
                }
            }
            return [dataPoints, graphCurrencies];
        }
    });
}
