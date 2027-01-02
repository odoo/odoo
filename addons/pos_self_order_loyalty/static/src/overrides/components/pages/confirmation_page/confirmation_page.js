import { patch } from "@web/core/utils/patch";
import { ConfirmationPage } from "@pos_self_order/app/pages/confirmation_page/confirmation_page";

patch(ConfirmationPage.prototype, {
    async beforePrintOrder() {
        const order = this.confirmedOrder;
        if (
            this.selfOrder.config.self_ordering_mode === "kiosk" &&
            order?.state === "paid" &&
            order.access_token
        ) {
            // The loyalty cards the order touched (points balance, coupons issued for a next
            // order) are only sent to the device holding the order's access token, never with
            // the payment result, which reaches every kiosk of the config
            try {
                await this.selfOrder.getUserDataFromServer([order.access_token]);
            } catch (error) {
                // The receipt is still printed, without the loyalty part
                console.warn(error);
            }
        }
        return super.beforePrintOrder(...arguments);
    },
});
