import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    canValidateInBackground() {
        const order = this.order;
        const asksGuestCount =
            this.pos.config.use_presets &&
            order.preset_id?.use_guest &&
            !order.isRefund &&
            !order.uiState.guestSetted;
        return !asksGuestCount && super.canValidateInBackground(...arguments);
    },
    async validateOrder(isForceValidate) {
        await this.pos.ensureGuestCustomerCount(this.pos.getOrder());
        return await super.validateOrder(...arguments);
    },
    async afterOrderValidation(suggestToSync = true) {
        const changedTables = this.order?.table_id?.children?.map((table) => table.id);
        // After the order has been validated the tables have no reason to be merged anymore.
        if (changedTables?.length) {
            this.pos.data.write("restaurant.table", changedTables, { parent_id: null });
        }
        return await super.afterOrderValidation(...arguments);
    },
});
