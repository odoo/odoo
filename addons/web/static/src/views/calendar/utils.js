import { ColorList } from "@web/core/colorlist/colorlist";
import { getStartOfLocalWeek } from "@web/core/l10n/dates";

export function convertRecordToEvent(record, forceAllDay = false) {
    const allDay =
        forceAllDay || record.isAllDay || record.end.diff(record.start, "hours").hours >= 24;
    let end = record.end;
    if (record.isAllDay || (allDay && end.toMillis() !== end.startOf("day").toMillis())) {
        end = end.plus({ days: 1 });
    }
    const event = {
        id: record.id,
        title: record.title,
        start: record.start.toISO(),
        end: end.toISO(),
        allDay,
    };
    const color = getColor(record.colorIndex);
    if (typeof color === "string") {
        event.color = color;
    }
    return event;
}

const CSS_COLOR_REGEX =
    /^((#[A-F0-9]{3})|(#[A-F0-9]{6})|((hsl|rgb)a?\(\s*(?:(\s*\d{1,3}%?\s*),?){3}(\s*,[0-9.]{1,4})?\))|)$/i;
const colorMap = new Map();
export function getColor(key) {
    if (!key) {
        return false;
    }
    if (colorMap.has(key)) {
        return colorMap.get(key);
    }

    // check if the key is a css color
    if (typeof key === "string" && key.match(CSS_COLOR_REGEX)) {
        colorMap.set(key, key);
    } else if (typeof key === "number") {
        colorMap.set(key, ((key - 1) % 55) + 1);
    } else {
        colorMap.set(key, (((colorMap.size + 1) * 5) % 24) + 1);
    }

    return colorMap.get(key);
}

/**
 * The palette color of a color index (see getColor) as a CSS value, which its producer sets in
 * the custom property the stylesheets of the calendars read: empty for a CSS color, which the
 * producers apply themselves.
 * @param {*} key
 * @returns {string}
 */
export function getPaletteColor(key) {
    const color = getColor(key);
    return typeof color === "string" ? "" : `var(--o-colors-${color || 0})`;
}

export function getBadgeColorClass(colorIndex) {
    return Number.isInteger(colorIndex) && colorIndex >= 0 && colorIndex < ColorList.COLORS.length
        ? `o_badge_color_${colorIndex}`
        : "";
}

/**
 * Formats a date span between two dates with various formatting options.
 * @param {DateTime} start
 * @param {DateTime} end
 * @param {Object} options
 * @param {string} [options.sameDayFormat] - Format string for when start and end are the same day. If not provided, the default is "DDD".
 * @returns {string}
 */
export function getFormattedDateSpan(start, end, options = {}) {
    const isSameDay = start.hasSame(end, "days");

    if (!isSameDay && start.hasSame(end, "month")) {
        // Simplify date-range if an event occurs into the same month (eg. "August 4-5, 2019")
        return start.toFormat("LLLL d") + "-" + end.toFormat("d, y");
    } else {
        return isSameDay
            ? start.toFormat(options.sameDayFormat ?? "DDD")
            : start.toFormat("DDD") + " - " + end.toFormat("DDD");
    }
}

export function joinClasses(...classes) {
    return classes.flat().filter(Boolean).join(" ");
}

/**
 * FullCalendar resolves the time zones with Temporal, which doesn't know the luxon fixed-offset
 * zones names (e.g. "UTC+1").
 *
 * @returns {string}
 */
export function getFullCalendarTimeZone() {
    const zone = luxon.Settings.defaultZone;
    return zone.isUniversal ? zone.formatOffset(0, "short") : zone.name;
}

/**
 * Props of the date picker navigating in a calendar: picking a date also adapts the scale.
 *
 * @param {import("./calendar_model").CalendarModel} model
 */
export function getDatePickerProps(model) {
    return {
        type: "date",
        showWeekNumbers: false,
        maxPrecision: "days",
        daysOfWeekFormat: "narrow",
        onSelect: (date) => {
            let scale = "week";

            if (model.date.hasSame(date, "day")) {
                const scales = ["month", "week", "day"];
                scale = scales[(scales.indexOf(model.scale) + 1) % scales.length];
            } else if (getStartOfLocalWeek(model.date).hasSame(getStartOfLocalWeek(date), "day")) {
                scale = "day";
            }

            model.load({ scale, date });
        },
        value: model.date,
    };
}
