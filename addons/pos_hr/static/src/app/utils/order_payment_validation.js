import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    async validateOrder(isForceValidate) {
        if (this.pos.config.module_pos_hr) {
            const cashier = this.pos.getCashier();
            if (cashier) {
                this.order.employee_id = cashier;
            } else if (!this.order.employee_id) {
                await this.pos.showLoginScreen();
                return false;
            }
        }

        await super.validateOrder(...arguments);
    },
});
