import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";
import { patch } from "@web/core/utils/patch";

patch(SplitBillScreen.prototype, {
    _getOrderName(order) {
        return order.table_id?.table_number.toString() || super._getOrderName(order);
    },

    async transferSplittedOrder(event) {
        // Prevents triggering the 'startTransferOrder' event listener
        event.stopPropagation();
        const totalQty = this.totOrderQty;
        const selectedQty = this.getNumberOfProducts();
        if (selectedQty > 0 && selectedQty !== totalQty) {
            this.isTransferred = true;
            await this.createSplittedOrder();
        }
        this.pos.startTransferOrder();
    },

    async createSplittedOrder() {
        const curOrderUuid = this.currentOrder.uuid;
        const originalOrder = this.pos.models["pos.order"].find((o) => o.uuid === curOrderUuid);
        originalOrder.setCustomerCount(originalOrder.getCustomerCount() - 1);
        await super.createSplittedOrder();
    },
});
