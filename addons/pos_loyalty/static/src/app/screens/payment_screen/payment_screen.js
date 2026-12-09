import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { LoyaltyCardPaymentPopup } from "@pos_loyalty/app/components/popups/loyalty_card_payment_popup/loyalty_card_payment_popup";

patch(PaymentScreen.prototype, {
    /**
     * A gift card or eWallet payment line needs the card it debits: ask for it, or, on a
     * refund, credit back the card that paid the refunded order.
     */
    async addNewPaymentLine(paymentMethod, args = {}) {
        if (!paymentMethod.isLoyaltyCardPayment || args.loyalty_card_id) {
            return super.addNewPaymentLine(...arguments);
        }
        if (this.isRefundOrder) {
            return this.addLoyaltyCardRefundLine(paymentMethod, args);
        }
        const card = await makeAwaitable(this.dialog, LoyaltyCardPaymentPopup, {
            paymentMethod,
        });
        if (!card) {
            return false;
        }
        return super.addNewPaymentLine(paymentMethod, { ...args, loyalty_card_id: card });
    },
    /**
     * Credit back a card that paid the refunded orders with the payment method, chosen by the
     * cashier when there are several, up to what it paid minus what this refund already credits.
     */
    async addLoyaltyCardRefundLine(paymentMethod, args) {
        const paidPerCard = new Map();
        for (const refundedOrder of new Set(
            this.currentOrder.lines.map((line) => line.refunded_orderline_id?.order_id)
        )) {
            for (const payment of refundedOrder?.payment_ids || []) {
                const card = payment.loyalty_card_id;
                if (payment.payment_method_id.id === paymentMethod.id && card) {
                    paidPerCard.set(card, (paidPerCard.get(card) || 0) + payment.amount);
                }
            }
        }
        if (!paidPerCard.size) {
            this.dialog.add(AlertDialog, {
                title: _t("No card to refund"),
                body: _t("Only an order paid with %s can be refunded with it.", paymentMethod.name),
            });
            return false;
        }
        let card = [...paidPerCard.keys()][0];
        if (paidPerCard.size > 1) {
            card = await makeAwaitable(this.dialog, SelectionPopup, {
                title: _t("Select the card to credit back"),
                list: [...paidPerCard.keys()].map((paidCard) => ({
                    id: paidCard.id,
                    item: paidCard,
                    label: paidCard.code,
                })),
            });
            if (!card) {
                return false;
            }
        }
        const credited = this.currentOrder.payment_ids
            .filter((payment) => payment.loyalty_card_id?.id === card.id && payment.amount < 0)
            .reduce((total, payment) => total - payment.amount, 0);
        const refundableAmount = paidPerCard.get(card) - credited;
        if (!this.pos.currency.isPositive(refundableAmount)) {
            this.dialog.add(AlertDialog, {
                title: _t("No amount to refund"),
                body: _t("This refund already credits back to %s what it paid.", card.code),
            });
            return false;
        }
        return super.addNewPaymentLine(paymentMethod, {
            ...args,
            loyalty_card_id: card,
            refundedAmount: refundableAmount,
        });
    },
});
