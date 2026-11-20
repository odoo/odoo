import { useService } from "@web/core/utils/hooks";
import { CalendarRenderer } from "@web/views/calendar/calendar_renderer";

import { TimeOffCalendarCommonRenderer } from "./common/calendar_common_renderer";
import { TimeOffCalendarYearRenderer } from "./year/calendar_year_renderer";

import { TimeOffDashboard } from "../../dashboard/time_off_dashboard";

export class TimeOffCalendarRenderer extends CalendarRenderer {
    static template = "hr_holidays.CalendarRenderer";
    static components = {
        ...TimeOffCalendarRenderer.components,
        day: TimeOffCalendarCommonRenderer,
        week: TimeOffCalendarCommonRenderer,
        month: TimeOffCalendarCommonRenderer,
        year: TimeOffCalendarYearRenderer,
        TimeOffDashboard,
    };

    setup() {
        super.setup();
        this.uiService = useService("ui");
    }

    get showDashboard() {
        // On the time off dashboard, the time off cards are above the calendar on small screens,
        // in the side panel otherwise
        return Boolean(this.props.model.meta.showDashboard) && this.uiService.isSmall;
    }
}
