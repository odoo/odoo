import { OrderDetailsDialog } from "@point_of_sale/app/screens/ticket_screen/order_details_dialog/order_details_dialog";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

patch(OrderDetailsDialog.prototype, {
    getOrderFields() {
        const order = this.props.order;
        return [
            ...super.getOrderFields(),
            {
                id: "shipping_date",
                label: order.pickup_later ? _t("Pickup Date") : _t("Shipping Date"),
                value: order.formatDateOrTime("shipping_date", "date"),
                condition: Boolean(order.shipping_date),
            },
        ];
    },
});
