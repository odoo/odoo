import { _t } from "@web/core/l10n/translation";
import { AttendeeCalendarSidePanel } from "@calendar/views/attendee_calendar/side_panel/attendee_calendar_side_panel";
import { CalendarController } from "@web/views/calendar/calendar_controller";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useArchiveOrUnlinkCalendarEvent } from "@calendar/views/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { onWillStart } from "@odoo/owl";
import { CalendarEventQuickCreateFormViewDialog } from "@calendar/views/calendar_form/calendar_event_quick_create";

const { DateTime } = luxon;

export class AttendeeCalendarController extends CalendarController {
    static template = "calendar.AttendeeCalendarController";
    static components = {
        ...AttendeeCalendarController.components,
        CalendarSidePanel: AttendeeCalendarSidePanel,
        QuickCreateFormView: CalendarEventQuickCreateFormViewDialog,
    };

    setup() {
        super.setup();
        this.actionService = useService("action");
        this.archiveOrUnlinkCalendarEvent = useArchiveOrUnlinkCalendarEvent();
        this.orm = useService("orm");
        useSetupAction({
            getGlobalState: () =>
                this.model.selectedFilters ? { calendarFilters: this.model.selectedFilters } : {},
        });
        onWillStart(async () => {
            this.isSystemUser = await user.hasGroup("base.group_system");
        });
    }

    onClickAddButton() {
        const focusDate = this.model.meta.date;
        const now = DateTime.now();
        const start =
            now.minute > 30
                ? focusDate.set({ hour: now.hour + 1, minute: 0, second: 0 })
                : focusDate.set({ hour: now.hour, minute: 30, second: 0 });
        this.createRecord({ start });
    }

    goToFullEvent(resId, additionalContext) {
        this.actionService.doAction(
            {
                type: "ir.actions.act_window",
                res_model: "calendar.event",
                views: [[false, "form"]],
                res_id: resId || false,
            },
            {
                additionalContext: {
                    ...this.props.context,
                    ...additionalContext,
                },
            }
        );
    }

    getQuickCreateFormViewProps(record) {
        const props = super.getQuickCreateFormViewProps(record);
        return {
            ...props,
            size: "md",
            context: { ...props.context, ...this.props.context },
            onRecordSave: async (record) => {
                // first ask fields for their changes, in case user was still typing
                await record.getChanges();
                const updates = {
                    ...(!record.data.name && { name: _t("(No Title)") }),
                };
                if (Object.keys(updates).length) {
                    await record.update(updates);
                }
                const saved = await record.save({ reload: false });
                if (saved) {
                    this.model.load();
                }
                return saved;
            },
        };
    }

    async editRecord(record, context = {}) {
        if (record.id) {
            return this.goToFullEvent(record.id, context);
        }
    }

    /**
     * @override
     */
    async deleteRecord(record) {
        if (
            user.partnerId === record.attendeeId &&
            user.partnerId === record.rawRecord.partner_id[0]
        ) {
            await this.archiveOrUnlinkCalendarEvent({
                requestedAction: "unlink",
                resId: record.id,
                isDraft: record.rawRecord.is_draft,
                partnerIds: record.rawRecord.partner_ids,
                recurrency: record.rawRecord.recurrency,
                start: record.start,
                defaultAction: () => this.displayDialog(ConfirmationDialog, this.deleteConfirmationDialogProps(record)),
            });
        } else {
            // Decline event
            this.orm
                .call("calendar.attendee", "do_decline", [record.calendarAttendeeId])
                .then(this.model.load.bind(this.model));
        }
    }
}
