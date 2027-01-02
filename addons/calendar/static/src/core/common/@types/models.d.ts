declare module "models" {
    import { CalendarEvent as CalendarEventClass } from "@calendar/core/common/calendar_event_model";

    export interface CalendarEvent extends CalendarEventClass {}
    export interface DiscussChannel {
        meeting_invited_member_ids: ChannelMember[];
    }

    export interface ResPartner {
        upcoming_meeting_ids: CalendarEvent[];
        inMeetingEndText: Readonly<string>;
    }

    export interface Store {
        "calendar.event": StaticMailRecord<CalendarEvent, typeof CalendarEventClass>;
    }

    export interface Models {
        "calendar.event": CalendarEvent;
    }
}
