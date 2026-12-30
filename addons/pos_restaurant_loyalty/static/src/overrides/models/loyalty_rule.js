import { LoyaltyRule } from "@pos_loyalty/app/models/loyalty_rule";
import { patch } from "@web/core/utils/patch";

patch(LoyaltyRule.prototype, {
    _countsForPoints(line) {
        return !line.isSplitPaymentLine && super._countsForPoints(line);
    },
});
