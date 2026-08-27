import { SelfOrder } from "@pos_self_order/app/services/self_order_service";
import { patch } from "@web/core/utils/patch";

patch(SelfOrder.prototype, {
    get acceptsPhoneIdentification() {
        // "SMS Enabled": the identification code is sent by SMS
        return super.acceptsPhoneIdentification || Boolean(this.config.module_pos_sms);
    },
});
