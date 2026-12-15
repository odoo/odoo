import { calendarView } from "@web/views/calendar/calendar_view";
import { EventEventCalendarModel } from "@event/views/event_event/calendar/event_event_calendar_model";
import { EventEventCalendarController } from "@event/views/event_event/calendar/event_event_calendar_controller";
import { registry } from "@web/core/registry";

export const EventEventCalendarView = {
    ...calendarView,
    Model: EventEventCalendarModel,
    Controller: EventEventCalendarController,
};

registry.category("views").add("event_event_calendar", EventEventCalendarView);
