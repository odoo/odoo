import { patch } from "@web/core/utils/patch";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";

patch(TicketScreen.prototype, {
    getRefundLinesDetails(refundDetail, destinationOrder) {
        const refundLine = refundDetail.line;
        const rounder = this.pos.models["decimal.precision"].find(
            (dp) => dp.name === "Product Unit"
        );
        const qtyLeftByLotName = refundLine.getQtyByLotName();
        const postedRefundLines = refundLine.refund_orderline_ids.filter(
            (item) => !["cancel", "draft"].includes(item.order_id.state)
        );
        for (const line of postedRefundLines) {
            for (const [lotName, qty] of line.getQtyByLotName()) {
                if (qtyLeftByLotName.has(lotName)) {
                    qtyLeftByLotName.set(lotName, qtyLeftByLotName.get(lotName) - qty);
                }
            }
        }
        const packLots = [];
        let qtyToRefund = refundDetail.qty;
        for (const [lotName, qtyLeft] of qtyLeftByLotName) {
            const lotQty = rounder.round(Math.min(qtyLeft, qtyToRefund));
            if (lotQty <= 0) {
                continue;
            }
            packLots.push(["create", { lot_name: lotName, qty: lotQty }]);
            qtyToRefund -= lotQty;
        }
        return {
            ...super.getRefundLinesDetails(refundDetail, destinationOrder),
            pack_lot_ids: packLots,
        };
    },
});
