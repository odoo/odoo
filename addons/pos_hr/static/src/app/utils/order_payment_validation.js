import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    get nextPage() {
        if (this.pos.config.module_pos_hr && !this.pos.getCashier()) {
            return { page: "LoginScreen", params: {} };
        }
        return super.nextPage;
    },
    async validateOrder(isForceValidate) {
        if (this.pos.config.module_pos_hr) {
            this.order.employee_id = this.pos.getCashier() || this.order.employee_id;
        }

        await super.validateOrder(...arguments);
    },
});
