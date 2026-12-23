import { computed, t } from "@odoo/owl";
import { DateTimePicker, dateTimePickerProps } from "@web/core/datetime/datetime_picker";
import { isInRange, today } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { range } from "@web/core/utils/numbers";
import { patch } from "@web/core/utils/patch";
import {
    adToBs,
    BS_MONTH_NAMES,
    BS_WEEKDAY_NAMES,
    bsToAd,
    bsWeekday,
    bsWeekOfYear,
    daysInMonth,
    getSupportedYears,
    toNepaliDigits,
} from "@l10n_np_calendar/bikram_sambat";

const { DateTime } = luxon;

const DAYS_PER_WEEK = 7;
const WEEKS_PER_MONTH = 6;
const GRID_COUNT = 10;
const GRID_MARGIN = 1;

dateTimePickerProps.bikramSambat = t.boolean().optional(false);

function bsMonthStart(year, month) {
    const index = year * 12 + month - 1;
    const wantedYear = Math.floor(index / 12);
    const { startYear, endYear } = getSupportedYears();
    const knownYear = Math.min(Math.max(wantedYear, startYear), endYear);
    return DateTime.fromObject(bsToAd({ year: knownYear, month: (index % 12) + 1, day: 1 })).plus({
        years: wantedYear - knownYear,
    });
}

function bsMonthRange(year, month) {
    const start = bsMonthStart(year, month);
    return [start, start.plus({ days: daysInMonth(year, month) - 1 }).endOf("day")];
}

function bsYearRange(year, yearCount = 1) {
    return [bsMonthStart(year, 1), bsMonthStart(year + yearCount, 1).minus({ milliseconds: 1 })];
}

function getBsLimits() {
    const { startYear, endYear } = getSupportedYears();
    return [bsMonthStart(startYear, 1), bsMonthRange(endYear, 12)[1]];
}

const getStartOfDecade = (date) => Math.floor(adToBs(date).year / 10) * 10;
const getStartOfCentury = (date) => Math.floor(adToBs(date).year / 100) * 100;

function formatAdSpan(start, end, unit) {
    if (unit === "year") {
        return `${start.year}–${end.year}`;
    }
    return start.year === end.year
        ? `${start.monthShort}–${end.monthShort} ${end.year}`
        : `${start.monthShort} ${start.year} – ${end.monthShort} ${end.year}`;
}

// Same shape as the date items of web.DateTimePicker, plus the AD label
const toDateItem = ({ isOutOfRange = false, isValid = true, label, adLabel = "", range, extraClass }) => ({
    id: range[0].toISODate(),
    includesToday: isInRange(today(), range),
    isOutOfRange,
    isValid,
    label: String(label),
    adLabel,
    range,
    extraClass,
});

const BS_PRECISION_LEVELS = new Map()
    .set("days", {
        mainTitle: _t("Select month"),
        nextTitle: _t("Next month"),
        prevTitle: _t("Previous month"),
        shift: (date, direction) => {
            const { year, month } = adToBs(date);
            return bsMonthStart(year, month + direction);
        },
        getTitle: (date) => {
            const { year, month } = adToBs(date);
            return `${BS_MONTH_NAMES[month - 1]} ${toNepaliDigits(year)}`;
        },
        getAdTitle: (date) => {
            const { year, month } = adToBs(date);
            return formatAdSpan(...bsMonthRange(year, month), "month");
        },
        getItems: (date, { maxDate, minDate, showWeekNumbers, isDateValid, dayCellClass }) => {
            const { year, month } = adToBs(date);
            const monthRange = bsMonthRange(year, month);
            // The Nepali week starts on Sunday
            let day = monthRange[0].minus({ days: bsWeekday({ year, month, day: 1 }) });
            const weeks = [];
            for (let w = 0; w < WEEKS_PER_MONTH; w++) {
                const days = [];
                let lastBsDate = null;
                for (let d = 0; d < DAYS_PER_WEEK; d++) {
                    const bsDate = adToBs(day);
                    lastBsDate = bsDate || lastBsDate;
                    const range = [day, day.endOf("day")];
                    days.push(
                        toDateItem({
                            isOutOfRange: !isInRange(day, monthRange),
                            isValid: isInRange(range, [minDate, maxDate]) && isDateValid?.(day),
                            label: bsDate ? toNepaliDigits(bsDate.day) : "",
                            adLabel: String(day.day),
                            range,
                            extraClass: dayCellClass?.(day) || "",
                        })
                    );
                    day = day.plus({ days: 1 });
                }
                // Numbered from its last day, so that the week of 1 Baisakh is week 1
                weeks.push({ number: lastBsDate ? toNepaliDigits(bsWeekOfYear(lastBsDate)) : "", days });
            }

            const daysOfWeek = [...BS_WEEKDAY_NAMES];
            if (showWeekNumbers) {
                daysOfWeek.unshift(["", _t("Week numbers"), ""]);
            }

            return [{ id: "__month__0", number: month, daysOfWeek, weeks }];
        },
    })
    .set("months", {
        mainTitle: _t("Select year"),
        nextTitle: _t("Next year"),
        prevTitle: _t("Previous year"),
        shift: (date, direction) => bsMonthStart(adToBs(date).year + direction, 1),
        getTitle: (date) => toNepaliDigits(adToBs(date).year),
        getAdTitle: (date) => formatAdSpan(...bsYearRange(adToBs(date).year), "year"),
        getItems: (date, { maxDate, minDate }) => {
            const { year } = adToBs(date);
            return BS_MONTH_NAMES.map((name, i) => {
                const range = bsMonthRange(year, i + 1);
                return toDateItem({
                    isValid: isInRange(range, [minDate, maxDate]),
                    label: name,
                    adLabel: `${range[0].monthShort}–${range[1].monthShort}`,
                    range,
                });
            });
        },
    })
    .set("years", {
        mainTitle: _t("Select decade"),
        nextTitle: _t("Next decade"),
        prevTitle: _t("Previous decade"),
        shift: (date, direction) => bsMonthStart(adToBs(date).year + 10 * direction, 1),
        getTitle: (date) =>
            toNepaliDigits(`${getStartOfDecade(date) - 1} - ${getStartOfDecade(date) + 10}`),
        getAdTitle: (date) => formatAdSpan(...bsYearRange(getStartOfDecade(date) - 1, 12), "year"),
        getItems: (date, { maxDate, minDate }) => {
            const startOfDecade = getStartOfDecade(date);
            return range(-GRID_MARGIN, GRID_COUNT + GRID_MARGIN).map((i) => {
                const year = startOfDecade + i;
                const range = bsYearRange(year);
                return toDateItem({
                    isOutOfRange: i < 0 || i >= GRID_COUNT,
                    isValid: isInRange(range, [minDate, maxDate]),
                    label: toNepaliDigits(year),
                    adLabel: formatAdSpan(...range, "year"),
                    range,
                });
            });
        },
    })
    .set("decades", {
        mainTitle: _t("Select century"),
        nextTitle: _t("Next century"),
        prevTitle: _t("Previous century"),
        shift: (date, direction) => bsMonthStart(adToBs(date).year + 100 * direction, 1),
        getTitle: (date) =>
            toNepaliDigits(`${getStartOfCentury(date) - 10} - ${getStartOfCentury(date) + 100}`),
        getAdTitle: (date) => formatAdSpan(...bsYearRange(getStartOfCentury(date) - 10, 111), "year"),
        getItems: (date, { maxDate, minDate }) => {
            const startOfCentury = getStartOfCentury(date);
            return range(-GRID_MARGIN, GRID_COUNT + GRID_MARGIN).map((i) => {
                const range = bsYearRange(startOfCentury + i * 10, 10);
                return toDateItem({
                    isOutOfRange: i < 0 || i >= GRID_COUNT,
                    isValid: isInRange(range, [minDate, maxDate]),
                    label: toNepaliDigits(startOfCentury + i * 10),
                    adLabel: formatAdSpan(...range, "year"),
                    range,
                });
            });
        },
    });

patch(DateTimePicker.prototype, {
    setup() {
        if (this.props.bikramSambat) {
            // The picker cannot go beyond the BS table
            const [bsMinDate, bsMaxDate] = getBsLimits();
            const { minDate, maxDate } = this;
            this.minDate = computed(() => DateTime.max(minDate(), bsMinDate));
            this.maxDate = computed(() => DateTime.min(maxDate(), bsMaxDate));
            this.swipeNeighbors = computed(() => ({
                previous: this.getBsNeighbor(-1),
                next: this.getBsNeighbor(1),
            }));
            this.adTitle = computed(
                () => this.activePrecisionLevel.getAdTitle?.(this.state.focusDate) || ""
            );
        }
        super.setup(...arguments);
    },

    get activePrecisionLevel() {
        return this.props.bikramSambat
            ? BS_PRECISION_LEVELS.get(this.state.precision)
            : super.activePrecisionLevel;
    },

    adjustFocus(values, focusedDateIndex, minDate = this.minDate(), maxDate = this.maxDate()) {
        if (!this.props.bikramSambat) {
            return super.adjustFocus(...arguments);
        }
        if (!this.shouldAdjustFocusDate && this.state.focusDate) {
            return;
        }
        const dateToFocus =
            values[focusedDateIndex] || values[focusedDateIndex === 1 ? 0 : 1] || today();
        this.shouldAdjustFocusDate = false;
        // Not the start of the AD month like core: it can be in the previous BS month
        this.state.focusDate = this.clamp(dateToFocus.startOf("day"), minDate, maxDate);
    },

    getBsNeighbor(direction) {
        const { getTitle, shift } = this.activePrecisionLevel;
        const date = this.clamp(shift(this.state.focusDate, direction));
        return String(getTitle(date)) === String(this.title()) ? null : date;
    },

    next(ev) {
        if (!this.props.bikramSambat) {
            return super.next(...arguments);
        }
        ev.preventDefault();
        this.state.focusDate = this.clamp(this.activePrecisionLevel.shift(this.state.focusDate, 1));
    },

    previous(ev) {
        if (!this.props.bikramSambat) {
            return super.previous(...arguments);
        }
        ev.preventDefault();
        this.state.focusDate = this.clamp(this.activePrecisionLevel.shift(this.state.focusDate, -1));
    },
});
