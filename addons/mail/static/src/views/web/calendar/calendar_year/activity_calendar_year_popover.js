import { ORM } from "@web/core/orm_plugin";
import { CalendarYearPopover } from "@web/views/calendar/calendar_year/calendar_year_popover";
import { usePlugin } from "@odoo/owl";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class ActivityCalendarYearPopover extends CalendarYearPopover {
    setup() {
        super.setup();
        this.orm = usePlugin(ORM);
        this.action = usePlugin(ActionPlugin);
    }

    async onRecordClick(record) {
        const action = await this.orm.call("mail.activity", "action_open_document", [
            record.rawRecord.id,
        ]);
        this.action.doAction(action, { onClose: () => this.props.model.load() });
        this.props.close();
    }
}
