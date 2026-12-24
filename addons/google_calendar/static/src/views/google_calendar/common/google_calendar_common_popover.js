/** @odoo-module **/

import { AttendeeCalendarCommonPopover } from "@calendar/views/attendee_calendar/common/attendee_calendar_common_popover";
import { patch } from "@web/core/utils/patch";

patch(AttendeeCalendarCommonPopover.prototype, {
    get isEventArchivable() {
        return super.isEventArchivable || (this.isCurrentUserOrganizer && this.props.record.rawRecord.google_id);
    },

    /**
     * An attendee or the organizer cannot edit a Google event only when its organizer does not
     * synchronize their calendar (see _is_google_synced_without_organizer).
     */
    get isGoogleOrganizerOnly() {
        return (
            !this.isEventEditable &&
            this.props.record.rawRecord.google_id &&
            this.isCurrentUserAttendee
        );
    },
});
