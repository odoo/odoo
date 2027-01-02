import {
    formatDate as _formatDate,
    formatDateTime as _formatDateTime,
    toLocaleDateString,
    toLocaleDateTimeString,
    today,
} from "@web/core/l10n/dates";
import { localization as l10n } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { humanSize } from "@web/core/utils/binary";
import {
    formatFloat as formatFloatNumber,
    humanNumber,
    insertThousandsSep,
} from "@web/core/utils/numbers";
import { exprToBoolean } from "@web/core/utils/strings";

import { markup } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { normalizeTimeStr } from "@web/core/l10n/time";

const { DateTime } = luxon;

// -----------------------------------------------------------------------------
// Exports
// -----------------------------------------------------------------------------

/**
 * @param {Object} [value] filename, size, etc. of the binary
 * @returns {string}
 */
export function formatBinary(value) {
    if (!value) {
        return "";
    } else if (value.filename) {
        return value.filename;
    } else if (value.size) {
        return humanSize(value.size);
    } else {
        return "(file)";
    }
}

/**
 * @param {boolean} value
 * @returns {string}
 */
export function formatBoolean(value) {
    return markup`
        <div class="o-checkbox d-inline-block me-2">
            <input id="boolean_checkbox" type="checkbox" class="form-check-input" disabled ${
                value ? "checked" : ""
            }/>
            <label for="boolean_checkbox" class="form-check-label"/>
        </div>`;
}

/**
 * @param {string} value
 * @param {Object} [options] additional options
 * @param {boolean} [options.isPassword=false] if true, returns '********'
 *   instead of the formatted value
 * @returns {string}
 */
export function formatChar(value, options) {
    if (options && options.isPassword) {
        return "*".repeat(value ? value.length : 0);
    }
    return value || "";
}
formatChar.extractOptions = ({ attrs }) => ({
    isPassword: exprToBoolean(attrs.password),
});

/**
 * @param {import("luxon").DateTime | false} value
 * @param {"date" | "datetime"} type
 * @param {"none" | "future" | "past"} [warning]
 * @returns {boolean}
 */
export function hasDateWarning(value, type, warning) {
    if (!value || !warning || warning === "none") {
        return false;
    }
    const referenceDate = type === "datetime" ? DateTime.local() : today();
    return warning === "future" ? value > referenceDate : value < referenceDate;
}

/**
 * @param {"future" | "past"} warning
 * @returns {string}
 */
export function getDateWarningMessage(warning) {
    return warning === "future" ? _t("This date is in the future") : _t("This date is in the past");
}

/**
 * @param {string} numericValue
 * @param {"future" | "past"} warning
 * @returns {string}
 */
export function getDateWarningTooltip(numericValue, warning) {
    return `${numericValue}: ${getDateWarningMessage(warning)}`;
}

function withDateWarning(formattedValue, numericValue, warning) {
    return markup`<span class="text-danger" data-tooltip="${getDateWarningTooltip(
        numericValue,
        warning
    )}">${formattedValue}</span>`;
}

/**
 * @param {import("luxon").DateTime | false} value
 * @param {Object} [options]
 * @param {boolean} [options.numeric]
 * @param {"none" | "future" | "past"} [options.warning]
 * @returns {string | import("@odoo/owl").Markup} a Markup when the warning applies
 */
export function formatDate(value, options = {}) {
    const { warning, ...formatOptions } = options;
    const formattedValue = formatOptions.numeric
        ? _formatDate(value, formatOptions)
        : toLocaleDateString(value);
    return hasDateWarning(value, "date", warning)
        ? withDateWarning(
              formattedValue,
              formatDate(value, { ...formatOptions, numeric: true }),
              warning
          )
        : formattedValue;
}
formatDate.extractOptions = ({ options }) => ({
    numeric: options.numeric ?? false,
    warning: options.warning,
});

/**
 * @param {import("luxon").DateTime | false} value
 * @param {Object} [options]
 * @param {boolean} [options.numeric]
 * @param {boolean} [options.showSeconds]
 * @param {boolean} [options.showTime]
 * @param {"none" | "future" | "past"} [options.warning]
 * @returns {string | import("@odoo/owl").Markup} a Markup when the warning applies
 */
export function formatDateTime(value, options = {}) {
    const { warning, ...formatOptions } = options;
    const { numeric, showSeconds, showTime } = formatOptions;
    if (numeric && showTime && !showSeconds) {
        options = { ...options, format: l10n.dateTimeFormat.replace(/:ss/, "") };
    }

    let formattedValue;
    if (options.numeric) {
        formattedValue =
            options.showTime === false
                ? _formatDate(value, options)
                : _formatDateTime(value, options);
    } else {
        formattedValue = toLocaleDateTimeString(value, options);
    }
    return hasDateWarning(value, "datetime", warning)
        ? withDateWarning(
              formattedValue,
              formatDateTime(value, { ...formatOptions, numeric: true }),
              warning
          )
        : formattedValue;
}
formatDateTime.extractOptions = ({ attrs, options }) => ({
    ...formatDate.extractOptions({ attrs, options }),
    showSeconds: options.show_seconds ?? false,
    showTime: options.show_time ?? true,
});

/**
 * Returns a string representing a float.  The result takes into account the
 * user settings (to display the correct decimal separator).
 *
 * @param {number | false} value the value that should be formatted
 * @param {Object} [options]
 * @param {number[]} [options.digits] the number of digits that should be used,
 *   instead of the default digits precision in the field.
 * @param {number} [options.minDigits] the minimum number of decimal digits to display.
 *   Displays maximum 6 decimal places if no precision is provided.
 * @param {boolean} [options.humanReadable] if true, large numbers are formatted
 *   to a human readable format.
 * @param {string} [options.decimalPoint] decimal separating character
 * @param {string} [options.thousandsSep] thousands separator to insert
 * @param {number[]} [options.grouping] array of relative offsets at which to
 *   insert `thousandsSep`. See `insertThousandsSep` method.
 * @param {number} [options.decimals] used for humanNumber formmatter
 * @param {boolean} [options.trailingZeros=true] if false, the decimal part
 *   won't contain unnecessary trailing zeros.
 * @returns {string}
 */
export function formatFloat(value, options = {}) {
    if (value === false) {
        return "";
    }
    if (!options.digits && options.field) {
        options.digits = options.field.digits;
    }
    if (!options.minDigits && options.field) {
        options.minDigits = options.field.min_display_digits;
    }
    return formatFloatNumber(value, options);
}
formatFloat.extractOptions = ({ attrs, options }) => {
    // Sadly, digits param was available as an option and an attr.
    // The option version could be removed with some xml refactoring.
    let digits;
    if (attrs.digits) {
        digits = JSON.parse(attrs.digits);
    } else if (options.digits) {
        digits = options.digits;
    }
    const minDigits = options.minDigits;
    const humanReadable = !!options.human_readable;
    const decimals = options.decimals || 0;
    const trailingZeros = !options.hide_trailing_zeros;
    return { decimals, digits, minDigits, humanReadable, trailingZeros };
};

/**
 * Returns a string representing a float value, from a float converted with a
 * factor.
 *
 * @param {number | false} value
 * @param {Object} [options]
 * @param {number} [options.factor=1.0] conversion factor
 * @returns {string}
 */
export function formatFloatFactor(value, options = {}) {
    if (value === false) {
        return "";
    }
    const factor = options.factor || 1;
    if (!options.digits && options.field) {
        options.digits = options.field.digits;
    }
    return formatFloatNumber(value * factor, options);
}
formatFloatFactor.extractOptions = ({ attrs, options }) => ({
    ...formatFloat.extractOptions({ attrs, options }),
    factor: options.factor,
});

/**
 * Returns a string representing a time value, from a Duration object.
 * The idea is that we sometimes want to display something like 1h 45m instead of 1.75,
 * or 0:15 instead of 0.25.
 *
 * @param {import("./parsers").Duration} value
 * @param {Object} [options]
 * @param {boolean} [options.showSeconds] if true, format like 1h 30m 20s otherwise, format like 1h 30m
 * @param {boolean} [options.numeric] if true, show the duration in the format set on the language
 * @param {import("./parsers").UnitOfTime} [options.unit="hours"] The unit of measure for the duration
 * @returns {string}
 */
export function formatDuration(value, options = {}) {
    if (value === false) {
        return "";
    }

    const showSeconds = options.showSeconds || options.unit === "seconds";
    const unit = options.unit || "hours";
    let seconds = (value.hours || 0) * 3600 + (value.minutes || 0) * 60 + (value.seconds || 0);
    let isNegative;

    if (seconds < 0) {
        isNegative = true;
        seconds = Math.abs(seconds);
    }

    const duration = {
        hours: Math.floor(seconds / 3600),
        minutes: showSeconds
            ? Math.floor((seconds % 3600) / 60)
            : Math.round((seconds % 3600) / 60),
        seconds: showSeconds ? Math.round(seconds % 60) : 0,
    };

    if (duration.seconds === 60) {
        duration.minutes += 1;
        duration.seconds = 0;
    }

    if (duration.minutes === 60) {
        duration.hours += 1;
        duration.minutes = 0;
    }

    let durationParts = new Intl.DurationFormat(l10n.locale, {
        style: options.numeric ? "digital" : "narrow",
        hoursDisplay: unit === "hours" || options.numeric ? "always" : "auto",
        minutesDisplay: "always",
        secondsDisplay: showSeconds ? "always" : "auto",
    })
        .formatToParts(duration)
        .filter((d) => d.type !== "literal");

    let formattedValue = "";
    if (options.numeric) {
        formattedValue = durationParts
            .filter((f) => f.type === "integer")
            .map((f) => normalizeTimeStr(f.value))
            .join(":");
    } else {
        if (
            duration.minutes === 0 &&
            unit !== "minutes" &&
            (!durationParts.some((d) => d.unit === "hour") ||
                !durationParts.some((d) => d.unit === "second"))
        ) {
            durationParts = durationParts.filter((d) => d.unit !== "minute");
        }
        durationParts.forEach((d) => {
            formattedValue += d.value;
            if (d.type === "unit") {
                formattedValue += " ";
            }
        });
        formattedValue = formattedValue.trim();
    }

    return `${isNegative ? "-" : ""}${formattedValue}`;
}

/**
 *
 * Returns a string representing a duration, from a float. The idea is that
 * we sometimes want to display something like 1h 45m instead of 1.75, or 0:15
 * instead of 0.25.
 *
 * @param {number} value
 * @param {Object} [options]
 * @param {boolean} [options.showSeconds] if true, format like 1:30:00 otherwise, format like 1:30
 * @param {boolean} [options.numeric] if true, show the duration in the format set on the language
 * @param {import("./parsers").UnitOfTime} [options.unit="hours"] The unit of mesure for the duration
 * @returns {string}
 */
export function formatFloatTime(value, options = {}) {
    if (value === false) {
        return "";
    }

    options.unit = options.unit || "hours";

    return formatDuration(
        {
            [options.unit]: value,
        },
        options
    );
}
formatFloatTime.extractOptions = ({ options }) => ({
    showSeconds: Boolean(options.show_seconds),
    numeric: Boolean(options.numeric),
    unit: options.unit,
});

export function formatTime(value, { showSeconds = false } = {}) {
    if (value === false || value < 0 || value >= 24) {
        return formatFloatTime(value, { showSeconds, numeric: true });
    }
    const format = showSeconds ? l10n.timeFormat : l10n.timeFormat.replace(":ss", "");
    const step = showSeconds ? 1000 : 60000;
    const ms = Math.min(Math.round((value * 3600000) / step) * step, 24 * 3600000 - step);
    return DateTime.fromMillis(ms, { zone: "utc" }).toFormat(format);
}

/**
 * Returns a string representing an integer.  If the value is false, then we
 * return an empty string.
 *
 * @param {number | false | null} value
 * @param {Object} [options]
 * @param {boolean} [options.humanReadable] if true, large numbers are formatted
 *   to a human readable format.
 * @param {boolean} [options.isPassword=false] if returns true, acts like
 * @param {string} [options.thousandsSep] thousands separator to insert
 * @param {number[]} [options.grouping] array of relative offsets at which to
 * @param {number} [options.decimals] used for humanNumber formmatter
 *   insert `thousandsSep`. See `insertThousandsSep` method.
 * @returns {string}
 */
export function formatInteger(value, options = {}) {
    if (value === false || value === null) {
        return "";
    }
    if (options.isPassword) {
        return "*".repeat(value.length);
    }
    if (options.humanReadable) {
        return humanNumber(value, options);
    }
    const grouping = options.grouping || l10n.grouping;
    const thousandsSep = "thousandsSep" in options ? options.thousandsSep : l10n.thousandsSep;
    return insertThousandsSep(value.toFixed(0), thousandsSep, grouping);
}
formatInteger.extractOptions = ({ attrs, options }) => ({
    decimals: options.decimals || 0,
    humanReadable: !!options.human_readable,
    isPassword: exprToBoolean(attrs.password),
});

/**
 * Returns a string representing a many2one value. The value is expected to be
 * either `false` or an array in the form [id, display_name] or an object
 * containing at least the key "display_name". The returned value will then be
 * the display name of the given value, or an empty string if the value is false.
 *
 * @param {[number, string] | { display_name: string } | false} value
 * @param {Object} [options] additional options
 * @param {boolean} [options.escape=false] if true, escapes the formatted value
 * @returns {string}
 */
export function formatMany2one(value, options) {
    let name;
    if (!value) {
        name = "";
    } else if ("display_name" in value ? value.display_name : value[1]) {
        name = "display_name" in value ? value.display_name : value[1];
    } else {
        name = String(_t("Unnamed"));
    }
    if (options && options.escape) {
        name = encodeURIComponent(name);
    }
    return name;
}

/**
 * Returns a string representing a one2many or many2many value. The value is
 * expected to be either `false` or an array of ids. The returned value will
 * then be the count of ids in the given value in the form "x record(s)".
 *
 * @param {number[] | false} value
 */
export function formatX2many(value) {
    const count = value.currentIds.length;
    if (count === 0) {
        return _t("No records");
    } else if (count === 1) {
        return _t("1 record");
    } else {
        return _t("%s records", count);
    }
}

/**
 * Returns a string representing a monetary value. The result takes into account
 * the user settings (to display the correct decimal separator, currency, ...).
 *
 * @param {number | false} value the value that should be formatted
 * @param {Object} [options]
 *   additional options to override the values in the python description of the
 *   field.
 * @param {number} [options.currencyId] the id of the 'res.currency' to use
 * @param {string} [options.currencyField] the name of the field whose value is
 *   the currency id (ignored if options.currency_id).
 *   Note: if not given it will default to the field "currency_field" value or
 *   on "currency_id".
 * @param {Object} [options.data] a mapping of field names to field values,
 *   required with options.currencyField
 * @param {boolean} [options.noSymbol] this currency has not a sympbol
 * @param {boolean} [options.humanReadable] if true, large numbers are formatted
 *   to a human readable format.
 * @param {[number, number]} [options.digits] the number of digits that should
 *   be used, instead of the default digits precision in the field.  The first
 *   number is always ignored (legacy constraint)
 * @returns {string}
 */
export function formatMonetary(value, options = {}) {
    // Monetary fields want to display nothing when the value is unset.
    // You wouldn't want a value of 0 euro if nothing has been provided.
    if (value === false) {
        return "";
    }

    let currencyId = options.currencyId;
    if (!currencyId && options.data) {
        const currencyField =
            options.currencyField ||
            (options.field && options.field.currency_field) ||
            "currency_id";
        const dataValue = options.data[currencyField];
        currencyId = dataValue?.id ?? dataValue;
    }
    return formatCurrency(value, currencyId, options);
}
formatMonetary.extractOptions = ({ options }) => ({
    noSymbol: options.no_symbol,
    currencyField: options.currency_field,
    trailingZeros: !options.hide_trailing_zeros,
});

/**
 * Returns a string representing the given value (multiplied by 100)
 * concatenated with '%'.
 *
 * @param {number | false} value
 * @param {Object} [options]
 * @param {boolean} [options.noSymbol] if true, doesn't concatenate with "%"
 * @returns {string}
 */
export function formatPercentage(value, options = {}) {
    value = value || 0;
    options = Object.assign({ trailingZeros: false, thousandsSep: "" }, options);
    if (!options.digits && options.field) {
        options.digits = options.field.digits;
    }
    const formatted = formatFloatNumber(value * 100, options);
    return `${formatted}${options.noSymbol ? "" : "%"}`;
}
formatPercentage.extractOptions = ({ attrs, options }) => ({
    ...formatFloat.extractOptions({ attrs, options }),
    noSymbol: options.no_symbol,
    trailingZeros: !(options.hide_trailing_zeros ?? true),
});

/**
 * Returns a string representing the value of the python properties field
 * or a properties definition field (see fields.py@Properties).
 *
 * @param {array|false} value
 * @param {Object} [field]
 *        a description of the field (note: this parameter is ignored)
 */
function formatProperties(value, field) {
    if (!value || !value.length) {
        return "";
    }
    return value.map((property) => property["string"]).join(", ");
}

/**
 * Returns a string representing the value of the reference field.
 *
 * @param {Object|false} value Object with keys "resId" and "displayName"
 * @param {Object} [options={}]
 * @returns {string}
 */
export function formatReference(value, options) {
    return formatMany2one(
        value ? { id: value.resId, display_name: value.displayName } : false,
        options
    );
}

/**
 * Returns a string representing the value of the many2one_reference field.
 *
 * @param {Object|false} value Object with keys "resId" and "displayName"
 * @returns {string}
 */
export function formatMany2oneReference(value) {
    return value ? formatMany2one({ id: value.resId, display_name: value.displayName }) : "";
}

/**
 * Returns a string of the value of the selection.
 * If the value is not found in the selection options, falls back to the raw value.
 *
 * @param {Object} [options={}]
 * @param {[string, string][]} [options.selection]
 * @param {Object} [options.field]
 * @returns {string}
 */
export function formatSelection(value, options = {}) {
    const selection = options.selection || (options.field && options.field.selection) || [];
    const option = selection.find((option) => option[0] === value);
    return option ? option[1] : value || "";
}

/**
 * Returns the value or an empty string if it's falsy.
 *
 * @param {string | false} value
 * @returns {string}
 */
export function formatText(value) {
    return value ? value.toString() : "";
}

/**
 * Returns the value.
 * Note that, this function is added to be coherent with the rest of the formatters.
 *
 * @param {html} value
 * @returns {html}
 */
export function formatHtml(value) {
    return value || "";
}

export function formatJson(value) {
    return (value && JSON.stringify(value)) || "";
}

registry
    .category("formatters")
    .add("binary", formatBinary)
    .add("boolean", formatBoolean)
    .add("char", formatChar)
    .add("date", formatDate)
    .add("datetime", formatDateTime)
    .add("duration", formatFloatTime)
    .add("float", formatFloat)
    .add("float_factor", formatFloatFactor)
    .add("html", formatHtml)
    .add("integer", formatInteger)
    .add("json", formatJson)
    .add("many2one", formatMany2one)
    .add("many2one_reference", formatMany2oneReference)
    .add("one2many", formatX2many)
    .add("many2many", formatX2many)
    .add("monetary", formatMonetary)
    .add("percentage", formatPercentage)
    .add("properties", formatProperties)
    .add("properties_definition", formatProperties)
    .add("reference", formatReference)
    .add("selection", formatSelection)
    .add("text", formatText);
