import { Component, proxy, t, useProps } from "@odoo/owl";
import { ActionSwiper } from "@web/core/action_swiper/action_swiper";
import { today } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import {
    adToBs,
    BS_MONTH_NAMES,
    bsWeekday,
    bsWeekOfYear,
    daysInMonth,
    getSupportedYears,
} from "@l10n_np_calendar/bikram_sambat";

const { Info } = luxon;

const BS_DATE = t.object({ year: t.number(), month: t.number(), day: t.number() });

const WEEKS_PER_MONTH = 6;
const DAYS_PER_WEEK = 7;
const YEARS_PER_GRID = 12;
const SWIPE_THRESHOLD = 50; // px
const SWIPE_FLICK_VELOCITY = 0.3; // px/ms

function shiftMonth(year, month, delta) {
    const index = year * 12 + (month - 1) + delta;
    const newYear = Math.floor(index / 12);
    const { startYear, endYear } = getSupportedYears();
    if (newYear < startYear || newYear > endYear) {
        return null;
    }
    return { year: newYear, month: (index % 12) + 1 };
}

function clampYear(year) {
    const { startYear, endYear } = getSupportedYears();
    return Math.min(endYear, Math.max(startYear, year));
}

function isSameDay(a, b) {
    return Boolean(a && b) && a.year === b.year && a.month === b.month && a.day === b.day;
}

function yearGridStart(year) {
    const decadeStart = Math.floor(year / 10) * 10 - 1;
    const { startYear, endYear } = getSupportedYears();
    return Math.min(Math.max(decadeStart, startYear), endYear - YEARS_PER_GRID + 1);
}

export class NpBsCalendar extends Component {
    static template = "l10n_np_calendar.NpBsCalendar";
    static components = { ActionSwiper };
    props = useProps({
        value: BS_DATE.optional(),
        onSelect: t.function(),
    });

    setup() {
        this.today = adToBs(today());
        const shown = this.props.value || this.today || { year: getSupportedYears().endYear, month: 1 };
        this.state = proxy({
            precision: "days", // "days" | "months" | "years"
            year: shown.year,
            month: shown.month,
        });
        // luxon's weekday names start on Monday, the BS week starts on Sunday
        const rotate = (names) => [names[6], ...names.slice(0, 6)];
        const longNames = rotate(Info.weekdays("long"));
        const narrowNames = rotate(Info.weekdays("narrow"));
        this.daysOfWeek = longNames.map((longName, i) => ({ longName, label: narrowNames[i] }));
    }

    get title() {
        const { precision, year, month } = this.state;
        if (precision === "days") {
            return `${BS_MONTH_NAMES[month - 1]} ${year}`;
        }
        if (precision === "months") {
            return String(year);
        }
        const start = yearGridStart(year);
        return `${start} - ${start + YEARS_PER_GRID - 1}`;
    }

    get zoomOutTitle() {
        return {
            days: _t("Select month"),
            months: _t("Select year"),
        }[this.state.precision];
    }

    get previousTitle() {
        return {
            days: _t("Previous month"),
            months: _t("Previous year"),
            years: _t("Previous decade"),
        }[this.state.precision];
    }

    get nextTitle() {
        return {
            days: _t("Next month"),
            months: _t("Next year"),
            years: _t("Next decade"),
        }[this.state.precision];
    }

    get canZoomOut() {
        return this.state.precision !== "years";
    }

    get canGoPrevious() {
        return Boolean(this.neighbour(-1));
    }

    get canGoNext() {
        return Boolean(this.neighbour(1));
    }

    neighbour(direction) {
        const { precision, year, month } = this.state;
        if (precision === "days") {
            const shifted = shiftMonth(year, month, direction);
            return shifted && { precision, ...shifted };
        }
        if (precision === "months") {
            const newYear = year + direction;
            const { startYear, endYear } = getSupportedYears();
            return newYear >= startYear && newYear <= endYear ? { precision, year: newYear, month } : null;
        }
        const newYear = clampYear(year + direction * 10);
        return yearGridStart(newYear) !== yearGridStart(year) ? { precision, year: newYear, month } : null;
    }

    previous() {
        this.goTo(this.neighbour(-1));
    }

    next() {
        this.goTo(this.neighbour(1));
    }

    goTo(page) {
        if (page) {
            Object.assign(this.state, page);
        }
    }

    zoomOut() {
        if (this.state.precision === "days") {
            this.state.precision = "months";
        } else if (this.state.precision === "months") {
            this.state.precision = "years";
        }
    }

    get swiperProps() {
        const previous = this.neighbour(-1);
        const next = this.neighbour(1);
        return {
            onLeftSwipe: next ? { action: () => this.goTo(next), slotName: "next" } : undefined,
            onRightSwipe: previous
                ? { action: () => this.goTo(previous), slotName: "previous" }
                : undefined,
            animationType: "forwards",
            renderSlotsOnSwipe: true,
            swipeThreshold: SWIPE_THRESHOLD,
            flickVelocity: SWIPE_FLICK_VELOCITY,
        };
    }

    getWeeks({ year, month }) {
        const cells = [];
        const previousMonth = shiftMonth(year, month, -1);
        const leadingDays = bsWeekday({ year, month, day: 1 });
        for (let i = leadingDays; i > 0; i--) {
            cells.push(
                previousMonth &&
                    this.dayCell(
                        { ...previousMonth, day: daysInMonth(previousMonth.year, previousMonth.month) - i + 1 },
                        true
                    )
            );
        }
        for (let day = 1; day <= daysInMonth(year, month); day++) {
            cells.push(this.dayCell({ year, month, day }, false));
        }
        const nextMonth = shiftMonth(year, month, 1);
        for (let day = 1; cells.length < WEEKS_PER_MONTH * DAYS_PER_WEEK; day++) {
            cells.push(nextMonth && this.dayCell({ ...nextMonth, day }, true));
        }
        const weeks = [];
        for (let i = 0; i < cells.length; i += DAYS_PER_WEEK) {
            const days = cells.slice(i, i + DAYS_PER_WEEK);
            // Number the week from its last day, so that the week containing
            // 1 Baisakh is week 1 even if it starts at the end of Chaitra.
            const lastDay = days.findLast(Boolean);
            weeks.push({ number: lastDay ? bsWeekOfYear(lastDay.bsDate) : "", days });
        }
        return weeks;
    }

    dayCell(bsDate, isOutOfRange) {
        return {
            id: `${bsDate.year}-${bsDate.month}-${bsDate.day}`,
            bsDate,
            isOutOfRange,
            isToday: isSameDay(bsDate, this.today),
            isSelected: isSameDay(bsDate, this.props.value),
        };
    }

    selectDay(bsDate) {
        this.props.onSelect(bsDate);
    }

    getMonthItems({ year }) {
        return BS_MONTH_NAMES.map((name, i) => ({
            id: i + 1,
            label: name,
            isToday: this.today?.year === year && this.today?.month === i + 1,
            isSelected: this.props.value?.year === year && this.props.value?.month === i + 1,
        }));
    }

    selectMonth(month) {
        this.state.month = month;
        this.state.precision = "days";
    }

    getYearItems({ year: pageYear }) {
        const start = yearGridStart(pageYear);
        const items = [];
        for (let i = 0; i < YEARS_PER_GRID; i++) {
            const year = start + i;
            items.push({
                id: year,
                label: String(year),
                isToday: this.today?.year === year,
                isSelected: this.props.value?.year === year,
            });
        }
        return items;
    }

    selectYear(year) {
        this.state.year = year;
        this.state.precision = "months";
    }
}
