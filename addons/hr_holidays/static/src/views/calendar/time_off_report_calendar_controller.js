import { TimeOffCalendarController } from "./calendar_controller";

export class TimeOffReportCalendarController extends TimeOffCalendarController {
    getAdditionalContext() {
        const context = super.getAdditionalContext();
        delete context.time_off_form_view_id;
        return context;
    }

    async editRecord(record, context = {}) {
        return this._editRecord(record, context, { canExpand: false });
    }
}
