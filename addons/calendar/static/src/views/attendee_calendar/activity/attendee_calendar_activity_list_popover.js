import { AttendeeCalendarActivityListPopoverItem } from "@calendar/views/attendee_calendar/activity/attendee_calendar_activity_list_popover_item";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { useService } from "@web/core/utils/hooks";

import { Component, onWillStart, t, usePlugin, useProps } from "@odoo/owl";

/**
 * @typedef {Object} Props
 * @property {number[]} activityIds
 * @property {Object} model
 * @property {function} close
 * @property {function} onActivityChanged
 * @extends {Component<Props, Env>}
 *
 * Highly inspired from the "ActivityListPopover" mail component.
 * Instead of managing the activities for a specific record (or specific selected records),
 * this component "activityIds" props refers to the user pending activities for a specific date.
 */
export class AttendeeCalendarActivityListPopover extends Component {
    static components = { AttendeeCalendarActivityListPopoverItem };
    static template = "calendar.AttendeeCalendarActivityListPopover";

    props = useProps({
        activityIds: t.any(),
        model: t.any(),
        close: t.any(),
        onActivityChanged: t.any(),
        onViewMeeting: t.any(),
    });

    setup() {
        super.setup();
        this.action = useService("action");
        this.store = usePlugin(StorePlugin);
        this.uiService = useService("ui");
        this.limit = this.uiService.isSmall ? false : 5;

        this.activityIds = this.props.activityIds;

        onWillStart(async () => {
            await this.store.fetchStoreData("mail.activity", { ids: this.activityIds });
        });
    }

    /**
     * Fetch the activities from the store.
     * Each activity is an Activity js Record.
     */
    get activities() {
        /** @type {import("models").Activity[]} */
        return (this.limit ? this.activityIds.slice(0, this.limit) : this.activityIds)
            .map((id) => this.store["mail.activity"].get(id))
            .filter(Boolean); // Do not consider activities removed from the store
    }

    /**
     * Open the mail.activity views with the current popover activities.
     */
    async onClickViewAll() {
        const action = await this.action.loadAction("mail.mail_activity_action_my");
        action.context = { force_search_count: 1 }; // remove default search
        action.domain = [["id", "in", this.activityIds]];
        this.props.close();
        this.action.doAction(action);
    }

    /**
     * When an activity is removed from the popover (marked done, rescheduled, on file uploaded),
     * remove the activity id from the props to update the template and
     * automatically close the popover when there's no activity left.
     */
    onRemoveActivityItem(activityId) {
        this.activityIds = this.activityIds.filter((id) => id !== activityId);
        if (!this.activityIds.length) {
            this.props.close();
        }
    }
}
