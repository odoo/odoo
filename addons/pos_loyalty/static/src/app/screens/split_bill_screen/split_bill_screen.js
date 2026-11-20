import { patch } from "@web/core/utils/patch";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";

patch(SplitBillScreen.prototype, {
    async _applySplitPricing(originalOrder, newOrder) {
        await super._applySplitPricing(...arguments);
        originalOrder.recomputeRewards();
        newOrder?.recomputeRewards();
    },
});
