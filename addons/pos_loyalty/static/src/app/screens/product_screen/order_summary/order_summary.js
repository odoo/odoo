import { _t } from "@web/core/l10n/translation";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ManageGiftCardPopup } from "@pos_loyalty/app/components/popups/manage_giftcard_popup/manage_giftcard_popup";
import { roundPrecision } from "@web/core/utils/numbers";

patch(OrderSummary.prototype, {
    /**
     * A loyalty reward line removes itself as soon as its quantity reaches 0 (see the
     * `pos.order.line` setQuantity override), which then auto-selects the next line. This
     * will reset the numpad buffer whenever a line is removed
     */
    async updateSelectedOrderline(params) {
        const order = this.pos.getOrder();
        const editedLine = order?.getSelectedOrderline();
        if (
            editedLine?.gift_card_vals?.code &&
            params.key !== "Backspace" &&
            params.key !== "Delete"
        ) {
            this.dialog.add(AlertDialog, {
                title: _t("Gift Card"),
                body: _t("You cannot change the quantity or the price of a physical gift card."),
            });
            return;
        }
        const editedRewardId = editedLine?.is_reward_line ? editedLine.reward_id?.id : null;
        await super.updateSelectedOrderline(params);
        if (
            editedRewardId &&
            order &&
            !order.getOrderlines().some((line) => line.reward_id?.id === editedRewardId)
        ) {
            this.numberBuffer.reset();
            this.pos.numpadMode = "quantity";
        }
    },
    roundPoints(points) {
        return roundPrecision(points, 0.01);
    },
    /**
     * Turn a gift-card sale line into a physical gift card: the cashier enters the card's
     * printed code and amount. The code is written on `gift_card_vals` and passed to the
     * server, which creates the real card from it when the order is saved.
     */
    manageGiftCard(line) {
        this.dialog.add(ManageGiftCardPopup, {
            title: _t("Sell/Manage physical gift card"),
            placeholder: _t("Enter Gift Card Number"),
            line,
            getPayload: (code, amount, expirationDate) => {
                code = code.trim();
                amount = parseFloat(amount);
                if (isNaN(amount)) {
                    return;
                }
                // A card code is unique regardless of case: reject it when another line on this
                // order already claims it, otherwise both lines would fund the same card.
                const lowerCode = code.toLowerCase();
                const duplicate = this.currentOrder
                    .getOrderlines()
                    .some(
                        (other) =>
                            other !== line &&
                            other.gift_card_vals?.code?.toLowerCase() === lowerCode
                    );
                if (duplicate) {
                    this.dialog.add(AlertDialog, {
                        title: _t("Validation Error"),
                        body: _t("A coupon/reward card must have a unique code."),
                    });
                    return;
                }
                line.setUnitPrice(amount);
                line.gift_card_vals = {
                    ...line.gift_card_vals,
                    code,
                    expiration_date: expirationDate,
                };
                this.pos.selectOrderLine(this.currentOrder, line);
            },
        });
    },
});
