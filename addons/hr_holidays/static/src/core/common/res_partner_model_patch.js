import { ResPartner } from "@mail/core/common/res_partner_model";
import { patch } from "@web/core/utils/patch";

/** @type {import("models").ResPartner} */
const resPartnerPatch = {
    outOfOfficeText() {
        if (!this.main_user_id && this.employee_id) {
            return this.employee_id.outOfOfficeText();
        }
        return super.outOfOfficeText();
    },
};
patch(ResPartner.prototype, resPartnerPatch);
