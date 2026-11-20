import { patch } from "@web/core/utils/patch";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";

patch(SplitBillScreen.prototype, {
    async _applySplitPricing(originalOrder, newOrder) {
        await super._applySplitPricing(...arguments);
        // The gift card stays on the original order, it can't pay more than what is left.
        originalOrder.recomputeRewards();
    },
});
