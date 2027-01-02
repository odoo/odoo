import { computed, onMounted, onPatched, signal, t, useProps } from "@odoo/owl";
import { DateTimePicker, dateTimePickerProps } from "@web/core/datetime/datetime_picker";
import { range } from "@web/core/utils/numbers";

const SWIPE_THRESHOLD = 50; // px

export class CalendarMobileDatePicker extends DateTimePicker {
    static template = "web.CalendarMobileDatePicker";
    props = useProps({
        ...dateTimePickerProps,
        onSwipeUp: t.function(),
    });

    #touch = null;

    monthStrip = signal.ref();
    years = computed(() => {
        const startOfYear = this.state.focusDate.startOf("year");
        return [-1, 0, 1].map((offset) => {
            const year = startOfYear.plus({ year: offset });
            return {
                label: year.toFormat("y"),
                months: range(12).map((month) => year.plus({ month })),
            };
        });
    });

    setup() {
        super.setup();
        onMounted(() => this.centerFocusedMonth("instant"));
        onPatched(() => {
            if (!this.isFocused(this.centeredMonth)) {
                // The strip gets other months when the year changes: a smooth scroll would start
                // from the wrong one.
                const isSameYear = this.centeredMonth.hasSame(this.state.focusDate, "year");
                this.centerFocusedMonth(isSameYear ? "auto" : "instant");
            }
        });
    }

    getItems(focusDate) {
        return super.getItems(focusDate).map((month) => ({
            ...month,
            weeks: month.weeks.filter((week) => week.days.some((day) => !day.isOutOfRange)),
        }));
    }

    isFocused(month) {
        return month.hasSame(this.state.focusDate, "month");
    }

    focusMonth(month) {
        this.state.focusDate = this.clamp(month);
    }

    centerFocusedMonth(behavior) {
        this.centeredMonth = this.state.focusDate;
        const strip = this.monthStrip();
        const button = strip.querySelector(".active");
        const left = button.offsetLeft - (strip.clientWidth - button.offsetWidth) / 2;
        strip.scrollTo({ left, behavior });
    }

    onTouchStart(ev) {
        const { clientX, clientY } = ev.touches[0];
        this.#touch = { clientX, clientY };
    }

    onTouchEnd(ev) {
        const { clientX, clientY } = ev.changedTouches[0];
        const distanceUp = this.#touch.clientY - clientY;
        const distanceX = Math.abs(this.#touch.clientX - clientX);
        if (distanceUp > SWIPE_THRESHOLD && distanceUp > distanceX) {
            this.props.onSwipeUp();
        }
    }
}
