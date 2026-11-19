import { ResUsers } from "@mail/core/common/res_users_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").ResUsers} */
const resUsersPatch = {
    outOfOfficePeriods() {
        const employee = this.employee_id || this.partner_id?.employee_id;
        return [...super.outOfOfficePeriods(), ...(employee?.outOfOfficePeriods() ?? [])];
    },
};
patch(ResUsers.prototype, resUsersPatch);
