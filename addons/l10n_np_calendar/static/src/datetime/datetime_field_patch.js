import { markup } from "@odoo/owl";
import { today } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { DateTimeField } from "@web/views/fields/datetime/datetime_field";
import { getDateWarningTooltip, hasDateWarning } from "@web/views/fields/formatters";
import { adToBs, BS_MONTH_NAMES, formatBsDate, toNepaliDigits } from "@l10n_np_calendar/bikram_sambat";

const { DateTime } = luxon;

export function isNepalCompany() {
    return user.activeCompany?.country_code === "NP";
}

/**
 * Same as the "date" and "datetime" formatters of web (views/fields/formatters.js),
 * with the date in Bikram Sambat. Returns null if the value cannot be shown in BS.
 */
export function formatInBs(value, type, options = {}) {
    if (!value || !isNepalCompany()) {
        return null;
    }
    if (type === "datetime") {
        value = value.setZone(options.tz || "default");
    }
    const bsDate = adToBs(value);
    if (!bsDate) {
        return null;
    }
    const { numeric, showSeconds, showTime = true, showDate = true, warning } = options;
    let formattedValue;
    if (numeric) {
        formattedValue = formatBsDate(bsDate, localization.dateFormat);
        if (type === "datetime" && showTime) {
            const timeFormat = showSeconds ? localization.timeFormat : localization.timeFormat.replace(/:ss/, "");
            formattedValue += ` ${value.toFormat(timeFormat)}`;
        }
    } else {
        // Like toLocaleDateString / toLocaleDateTimeString of web: order and words from the locale
        let format = { ...DateTime.DATE_MED };
        if (type === "datetime") {
            format = { ...DateTime.DATETIME_MED_WITH_SECONDS };
            if (!showSeconds) {
                delete format.second;
            }
            if (!showDate) {
                delete format.day;
                delete format.month;
                delete format.year;
            }
            if (!showTime) {
                delete format.hour;
                delete format.minute;
            }
        }
        if (adToBs(today())?.year === bsDate.year) {
            delete format.year;
        }
        const bsParts = {
            year: toNepaliDigits(bsDate.year),
            month: BS_MONTH_NAMES[bsDate.month - 1],
            day: toNepaliDigits(bsDate.day),
        };
        formattedValue = value
            .toLocaleParts(format)
            .map((part) => bsParts[part.type] ?? part.value)
            .join("");
    }
    if (!hasDateWarning(value, type, warning)) {
        return formattedValue;
    }
    const numericValue = formatInBs(value, type, { ...options, numeric: true, warning: "none" });
    return markup`<span class="text-danger" data-tooltip="${getDateWarningTooltip(
        numericValue,
        warning
    )}">${formattedValue}</span>`;
}

patch(DateTimeField.prototype, {
    get isBsCalendar() {
        return isNepalCompany() && ["date", "datetime"].includes(this.field.type);
    },

    getPickerProps() {
        return { ...super.getPickerProps(), bikramSambat: this.isBsCalendar };
    },

    getFormattedValue(valueIndex, numeric = this.props.numeric) {
        const values = this.values;
        const value = values[valueIndex];
        if (!this.isBsCalendar || !value) {
            return super.getFormattedValue(...arguments);
        }
        // Same options as core: the end of a range does not repeat the date of the same day
        const { showSeconds, showTime } = this.props;
        const showDate =
            !showTime || valueIndex !== 1 || !values[0] || !values[0].hasSame(value, "day");
        return (
            formatInBs(value, this.field.type, { numeric, showSeconds, showTime, showDate }) ||
            super.getFormattedValue(...arguments)
        );
    },

    onBsKeydown(ev, valueIndex) {
        const fieldName = valueIndex ? this.endDateField : this.startDateField;
        if (
            ["Backspace", "Delete"].includes(ev.key) &&
            this.values[valueIndex] &&
            !this.isRequired(fieldName)
        ) {
            ev.preventDefault();
            this.props.record.update({ [fieldName]: false });
        }
    },
});

const formatters = registry.category("formatters");
for (const type of ["date", "datetime"]) {
    const standardFormatter = formatters.get(type);
    const formatter = (value, options = {}) =>
        formatInBs(value, type, options) ?? standardFormatter(value, options);
    Object.assign(formatter, standardFormatter);
    formatters.add(type, formatter, { force: true });
}
