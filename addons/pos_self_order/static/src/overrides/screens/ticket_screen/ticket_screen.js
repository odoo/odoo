import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { onWillUnmount } from "@odoo/owl";

patch(TicketScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onWillUnmount(() => {
            if (this.pos.config.useDynamicQr) {
                this.pos.ui.stopCameraScan();
            }
        });
    },
    getStatus(order) {
        if (order.source !== "kiosk" && order.source !== "mobile") {
            return super.getStatus(order);
        }

        if (order.state === "cancel") {
            return _t("Cancelled");
        } else if (order.finalized) {
            if (order.raw.account_move) {
                return _t("Invoiced");
            }

            return _t("Paid");
        } else {
            return _t("Ongoing");
        }
    },
    _getScannedOrderDomain(params) {
        const token = params.get("order_identifier");
        return token
            ? [
                  ["access_token", "=", token],
                  ["config_id", "=", this.pos.config.id],
              ]
            : super._getScannedOrderDomain(...arguments);
    },
    async _findScannedOrder(params) {
        const token = params.get("order_identifier");
        const localOrder =
            token && this.pos.models["pos.order"].find((o) => o.access_token === token);
        return localOrder || super._findScannedOrder(...arguments);
    },
    getTableTag(order) {
        return super.getTableTag(order) || order?.self_ordering_table_id?.table_number;
    },
    _getSearchFields() {
        return Object.assign({}, super._getSearchFields(...arguments), {
            SOURCE: {
                repr: (order) => order.source,
                displayName: _t("Source"),
                modelFields: ["source"],
            },
        });
    },
});
