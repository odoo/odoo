import { patch } from "@web/core/utils/patch";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

const { DateTime } = luxon;

patch(PaymentScreen.prototype, {
    getShippingDate() {
        const saleOrder = this.currentOrder.lines.find(
            (line) => line.sale_order_origin_id
        )?.sale_order_origin_id;
        const deliveryDate = saleOrder?.commitment_date || saleOrder?.expected_date;
        if (this.currentOrder.shipping_date || !deliveryDate) {
            return super.getShippingDate();
        }
        // Only a default for the popup: ship later stays off until the cashier confirms it.
        return DateTime.max(deliveryDate.startOf("day"), DateTime.now().startOf("day"));
    },
});
