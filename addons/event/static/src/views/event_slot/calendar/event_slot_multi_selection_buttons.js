import { useScope } from "@odoo/owl";
import { Time } from "@web/core/l10n/time";
import { MultiCreatePopover } from "@web/views/view_components/multi_create_popover";
import { MultiSelectionButtons } from "@web/views/view_components/multi_selection_buttons";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;

class EventSlotCalendarMultiCreatePopover extends MultiCreatePopover {
    scope = useScope();

    /**
     * @override
     * Move the end time if the new start time is after it, keeping the same duration.
     */
    setMultiCreateTimeRange(timeRange) {
        const { start: oldStart, end } = this.multiCreateData.timeRange;
        super.setMultiCreateTimeRange(timeRange);
        const start = timeRange.start?.toDateTime();
        if (start && end?.toDateTime() <= start) {
            // One hour if there was no valid duration, 23:55 at the latest
            const duration = end.toDateTime() - oldStart?.toDateTime();
            const newEnd = start.plus(duration > 0 ? duration : { hours: 1 });
            const lastEnd = start.set({ hour: 23, minute: 55 });
            this.multiCreateData.timeRange.end = new Time(DateTime.min(newEnd, lastEnd));
            this.scope.render();
        }
    }
}

export class EventSlotCalendarMultiSelectionButtons extends MultiSelectionButtons {
    static components = {
        ...MultiSelectionButtons.components,
        Popover: EventSlotCalendarMultiCreatePopover,
    };
    // Add a hint to ensure users understand they need to click on a date to add slots.
    static template = "event.EventSlotCalendarMultiSelectionButtons";

    setup() {
        super.setup();
        this.uiService = useService("ui");
    }
};
