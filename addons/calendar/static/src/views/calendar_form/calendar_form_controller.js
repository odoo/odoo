import { FormController } from "@web/views/form/form_controller";
import { useAskRecurrenceUpdatePolicy } from "@calendar/views/ask_recurrence_update_policy_hook";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";

export class CalendarFormController extends FormController {
    setup() {
        super.setup();
        this.actionService = useService("action");
        this.askRecurrenceUpdatePolicy = useAskRecurrenceUpdatePolicy();
    }

    /**
     * @override
     */
    async beforeExecuteActionButton(clickParams) {
        const action = clickParams.name;
        if (action === "clear_videocall_location") {
            this.model.root.clearLocation();
            return false;
        } else if (action === "set_discuss_videocall_location") {
            this.model.root.setLocation();
            return false;
        }
        return super.beforeExecuteActionButton(...arguments);
    }

    /**
     * Custom delete function for calendar events, which can call the unlink action or not.
     * When the only attendee is the organizer, it performs the default delete (or archives recurring events).
     * Otherwise, it calls the unlink action on the server.
     */
    async deleteRecord() {
        const record = this.model.root;
        const partnerIds = record.data.partner_ids.resIds;
        const isOnlyOrganizer =
            partnerIds.length === 1 &&
            partnerIds[0] === user.partnerId &&
            record.data.user_id?.id === user.userId;
        if (isOnlyOrganizer) {
            if (record.data.recurrency) {
                const recurrenceUpdate = await this.askRecurrenceUpdatePolicy();
                if (recurrenceUpdate) {
                    await this._archiveRecord(record.resId, recurrenceUpdate);
                }
            } else {
                await super.deleteRecord(...arguments);
            }
        } else {
            await this.orm.call("calendar.event", "action_unlink_event", [
                this.model.root.resId,
                this.model.root.data.partner_ids.resIds,
                this.model.root.data.recurrence_update,
            ])
            .then((action) => {
                if (action && action.context) {
                    this.actionService.doAction(action);
                } else {
                    this.actionService.doAction({
                        type: "ir.actions.act_window",
                        name: "Meetings",
                        res_model: "calendar.event",
                        view_mode: "calendar",
                        views: [[false, "calendar"]],
                        target: "current",
                    });
                }
            });
        }
    }

    /**
     * Archives a calendar event record.
     *
     * @param {number} id - The ID of the record to archive.
     * @param {boolean} recurrenceUpdate - Indicates how the archive of a recurring event will be updated.
     */
    async _archiveRecord(id, recurrenceUpdate) {
        if (!recurrenceUpdate) {
            await this.orm.call(this.model.root.resModel, "action_archive", [[id]]);
        } else {
            await this.orm.call(this.model.root.resModel, "action_mass_archive", [
                [id], recurrenceUpdate
            ]);
        }
        await this.model.root.discard();
        this.env.config.historyBack();
    }
}
