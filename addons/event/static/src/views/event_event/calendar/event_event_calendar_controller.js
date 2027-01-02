import { CalendarController } from "@web/views/calendar/calendar_controller";
import { EventEventCalendarSidePanel } from "@event/views/event_event/calendar/event_event_calendar_side_panel";

export class EventEventCalendarController extends CalendarController {
    static components = {
        ...CalendarController.components,
        CalendarSidePanel: EventEventCalendarSidePanel,
    };
}
