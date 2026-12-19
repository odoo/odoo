import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";

import { CalendarYearPopover } from "@web/views/calendar/calendar_year/calendar_year_popover";
import { getFormattedDateSpan } from "@web/views/calendar/utils";
import { getLeaveLastMoment } from "../utils";

export class TimeOffCalendarYearPopover extends CalendarYearPopover {
    static components = { Dialog };
    static template = "web.CalendarYearPopover";
    static subTemplates = {
        ...CalendarYearPopover.subTemplates,
        body: "hr_holidays.MandatoryDayCalendarYearPopover.body",
        record: "hr_holidays.CalendarYearPopover.record",
    };

    /**
     * @override
     * Groups are named by the days their leaves cover, not by the bound that closes them.
     */
    groupRecords() {
        const recordGroups = {};
        for (const group of super.groupRecords()) {
            const end = getLeaveLastMoment(group.records[0]);
            const title = getFormattedDateSpan(group.start, end);
            const recordGroup = (recordGroups[title] ??= { ...group, title, end, records: [] });
            recordGroup.start = luxon.DateTime.min(recordGroup.start, group.start);
            recordGroup.end = luxon.DateTime.max(recordGroup.end, end);
            recordGroup.records.push(...group.records);
        }
        return Object.values(recordGroups);
    }
}

/**
 * The popover of the time off requests: the day clicked, its mandatory days, then a card per
 * time off with its dates and duration instead of its description.
 */
export class TimeOffRequestCalendarYearPopover extends TimeOffCalendarYearPopover {
    static subTemplates = {
        ...TimeOffCalendarYearPopover.subTemplates,
        body: "hr_holidays.TimeOffRequestCalendarYearPopover.body",
        record: "hr_holidays.TimeOffRequestCalendarYearPopover.record",
    };

    get dateHeading() {
        return this.props.date.toLocaleString(luxon.DateTime.DATE_MED);
    }

    get mandatoryDays() {
        return this.props.records.filter((record) => record.id < 0);
    }

    /** In the order of the date groups they used to be listed in. */
    get leaves() {
        return this.recordGroups
            .flatMap((group) => group.records)
            .filter((record) => record.id >= 0);
    }

    /** "Dec 14-16: 3 days", "Dec 30 - Jan 2: 4 days", like the date spans of the calendars. */
    getDatesAndDuration(record) {
        const { start } = record;
        const end = luxon.DateTime.max(start, getLeaveLastMoment(record));
        let dates;
        if (start.hasSame(end, "day")) {
            dates = start.toFormat("LLL d");
        } else if (start.hasSame(end, "month")) {
            dates = `${start.toFormat("LLL d")}-${end.toFormat("d")}`;
        } else {
            const format = start.hasSame(end, "year") ? "LLL d" : "LLL d, y";
            dates = `${start.toFormat(format)} - ${end.toFormat(format)}`;
        }
        return _t("%(dates)s: %(duration)s", {
            dates,
            duration: record.rawRecord.duration_display,
        });
    }
}
