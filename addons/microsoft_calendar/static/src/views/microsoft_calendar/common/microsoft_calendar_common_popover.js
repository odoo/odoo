/** @odoo-module **/

import { AttendeeCalendarCommonPopover } from "@calendar/views/attendee_calendar/common/attendee_calendar_common_popover";
import { patch } from "@web/core/utils/patch";

patch(AttendeeCalendarCommonPopover.prototype, {
    get isEventArchivable() {
        return super.isEventArchivable || (this.isCurrentUserOrganizer && this.props.record.rawRecord.microsoft_id);
    },

    /**
     * An attendee or the organizer cannot edit an Outlook event only when its organizer does not
     * synchronize their calendar (see _is_microsoft_synced_without_organizer).
     */
    get isOutlookOrganizerOnly() {
        return (
            !this.isEventEditable &&
            this.props.record.rawRecord.microsoft_id &&
            this.isCurrentUserAttendee
        );
    },
});
