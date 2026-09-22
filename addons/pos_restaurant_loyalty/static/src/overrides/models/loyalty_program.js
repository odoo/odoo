import { LoyaltyProgram } from "@pos_loyalty/app/models/loyalty_program";
import { patch } from "@web/core/utils/patch";

patch(LoyaltyProgram.prototype, {
    _countsForRefundReversal(line) {
        return !line.isSplitPaymentLine && super._countsForRefundReversal(line);
    },
});
