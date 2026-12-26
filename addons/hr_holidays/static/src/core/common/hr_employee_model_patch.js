import { HrEmployee } from "@hr/core/common/hr_employee_model";

import { formatOutOfOffice } from "@mail/core/common/out_of_office";
import { fields } from "@mail/model/misc";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").HrEmployee} */
const hrEmployeePatch = {
    setup() {
        super.setup();
        this.leave_back_datetime = fields.Datetime();
        this.leave_back_in_afternoon = false;
        this.leave_date_to = fields.Date();
        this.leave_next_datetime = fields.Datetime();
    },
    /** The time off in progress, else the one taking the whole next working day. */
    outOfOfficePeriods() {
        if (this.leave_date_to) {
            return [
                {
                    back: this.leave_back_datetime || this.leave_date_to,
                    backInAfternoon: this.leave_back_in_afternoon,
                },
            ];
        }
        if (this.leave_next_datetime) {
            return [{ start: this.leave_next_datetime, wholeDay: true }];
        }
        return [];
    },
    outOfOfficeText() {
        return formatOutOfOffice(this.outOfOfficePeriods(), this.store.startOfToday);
    },
};
patch(HrEmployee.prototype, hrEmployeePatch);
