import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    async validateOrder(isForceValidate) {
        if (this.pos.config.module_pos_hr && !this.background) {
            this.order.employee_id = this.pos.accessRight.loggedCashier;
        }

        await super.validateOrder(...arguments);
    },
});
