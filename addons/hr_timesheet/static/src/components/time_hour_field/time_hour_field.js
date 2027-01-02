import { registry } from "@web/core/registry";
import {_t} from "@web/core/l10n/translation";
import { DurationField } from "@web/views/fields/duration/duration_field";

export class TimeHourField extends DurationField {
    get formattedValue() {
        const unitAmount = super.formattedValue;
        const [hourStr, minuteStr] = unitAmount.split(":");
        const hours = parseInt(hourStr, 10);
        const minutes = parseInt(minuteStr, 10);
        return minutes ? _t("%(hours)sh%(minutes)s", { hours, minutes }) : _t("%(hours)sh", { hours });
    }
}
export const timeHourField = {
    component: TimeHourField,
};

registry.category("fields").add("time_hour_uom", timeHourField);
