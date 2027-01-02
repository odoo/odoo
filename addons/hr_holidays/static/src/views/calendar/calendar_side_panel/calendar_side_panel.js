import { CalendarSidePanel } from "@web/views/calendar/calendar_side_panel/calendar_side_panel";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { Cache } from "@web/core/utils/cache";
import { useAsyncComputed, useService } from "@web/core/utils/hooks";
import { computed, useProps } from "@odoo/owl";
import { useSubEnv } from "@web/owl2/utils";
import { BannerRenderer } from "@web/views/banner/banner_renderer";

export class TimeOffCalendarSidePanel extends CalendarSidePanel {
    static components = {
        ...CalendarSidePanel.components,
        BannerRenderer,
    };
    static template = "hr_holidays.TimeOffCalendarSidePanel";
    props = useProps(["model", "editRecord", "initialFolded", "onToggle", "inBottomSheet", "newAllocationRequest"]);

    setup() {
        super.setup();

        this.orm = useService("orm");
        useSubEnv({ inTimeOffSidePanel: true });
        this.getFormattedDateSpan = function getFormattedDateSpan(start, end) {
            const n = "numeric";
            const s = "short";
            const isSameDay = start.hasSame(end, "days");
            if (isSameDay) {
                return start.toLocaleString({ month: s, day: n, year: n });
            }
            return (
                start.toLocaleString({ month: s, day: n, year: n }) +
                " - " +
                end.toLocaleString({ month: s, day: n, year: n })
            );
        };

        this._specialDaysCache = new Cache(
            (start, end) => this.fetchSpecialDays(start, end),
            (start, end) => `${serializeDateTime(start)},${serializeDateTime(end)}`
        );

        this.currentDateTime = luxon.DateTime.now();

        this.specialDays = useAsyncComputed(() => this.getSpecialDays());
        this.bankHolidays = computed(() =>
            this._filterUpcomingOrCurrentMonth(
                this._mapIsoToDatetimes(this.specialDays().bankHolidays || [])
            )
        );
        this.mandatoryDays = computed(() =>
            this._mapIsoToDatetimes(this.specialDays().mandatoryDays || [])
        );
    }

    get showDashboard() {
        return Boolean(this.env.bannerModel) && !this.uiService.isSmall && !this.props.inBottomSheet;
    }

    get hasTimeOffCards() {
        const { allocation_data, allocations_number } = this.env.bannerModel.data;
        return Boolean(allocation_data?.length || allocations_number);
    }

    _mapIsoToDatetimes(days) {
        return days.map((day) => {
            day.start = luxon.DateTime.fromISO(day.start);
            day.end = luxon.DateTime.fromISO(day.end);
            return day;
        });
    }

    // Anchored on the real current date (not the period shown by the calendar), so
    // browsing to a past period intentionally empties these sections. Shared with
    // l10n_in_hr_holidays, which patches this class to filter its own holiday list
    // the same way.
    _filterUpcomingOrCurrentMonth(days) {
        const startOfMonth = this.currentDateTime.startOf("month");
        return days.filter((day) => day.end >= startOfMonth);
    }

    fetchSpecialDays(start, end) {
        const context = {
            employee_id: this.props.model.employeeId,
        };
        return this.orm.call(
            "hr.employee",
            "get_special_days_data",
            [serializeDate(start, "datetime"), serializeDate(end, "datetime")],
            {
                context: context,
            }
        );
    }

    async getSpecialDays() {
        const { rangeStart, rangeEnd } = this.props.model;
        return await this._specialDaysCache.read(rangeStart, rangeEnd);
    }
}
