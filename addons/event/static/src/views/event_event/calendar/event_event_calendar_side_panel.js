import { CalendarSidePanel } from "@web/views/calendar/calendar_side_panel/calendar_side_panel";
import { EventEventCalendarFilterSection } from "@event/views/event_event/calendar/event_event_calendar_filter_section";

export class EventEventCalendarSidePanel extends CalendarSidePanel {
    static components = {
        ...CalendarSidePanel.components,
        FilterSection: EventEventCalendarFilterSection,
    };
}
