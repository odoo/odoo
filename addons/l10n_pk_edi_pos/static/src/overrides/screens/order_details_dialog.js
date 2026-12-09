import { OrderDetailsDialog } from "@point_of_sale/app/screens/ticket_screen/order_details_dialog/order_details_dialog";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";
import { useService } from "@web/core/utils/hooks";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";

patch(OrderDetailsDialog.prototype, {
    setup() {
        super.setup();
        this.notification = useService("notification");
        this.sendToFbr = useTrackedAsync(this._sendOrderToFbr.bind(this));
    },

    async _sendOrderToFbr() {
        const order = this.props.order;
        let reason;
        try {
            await this.pos.data.call("pos.order", "action_l10n_pk_edi_pos_resend", [[order.id]]);
            await this.pos.data.loadServerOrders([["id", "=", order.id]]);
            if (!order.isFbrUnsuccessful()) {
                this.notification.add(
                    _t(
                        "The order was sent to the FBR. FBR invoice number: %s",
                        order.l10n_pk_edi_pos_invoice_number
                    ),
                    { type: "success" }
                );
                return;
            }
            reason = order.l10n_pk_edi_pos_error;
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                this.notification.add(
                    _t(
                        "Connection lost. The order was not sent to the FBR. Try again once you are back online."
                    ),
                    { type: "warning" }
                );
                return;
            }
            reason = error instanceof RPCError && error.data.message;
        }
        this.notification.add(
            reason
                ? _t("The order could not be sent to the FBR: %s", reason)
                : _t("The order could not be sent to the FBR."),
            { type: "danger" }
        );
    },

    getOrderFields() {
        const fields = super.getOrderFields();
        if (!this.pos.config.l10n_pk_edi_pos_enabled) {
            return fields;
        }
        const order = this.props.order;
        const status = order.getFbrStatusLabel();
        fields.push(
            {
                id: "l10n_pk_edi_pos_state",
                label: _t("FBR State"),
                value: status,
                condition: Boolean(status),
            },
            {
                id: "l10n_pk_edi_pos_invoice_number",
                label: _t("FBR Invoice Number"),
                value: order.l10n_pk_edi_pos_invoice_number,
                condition: Boolean(order.l10n_pk_edi_pos_invoice_number),
            }
        );
        return fields;
    },
});
