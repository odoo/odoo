import { patch } from "@web/core/utils/patch";
import { PaymentScreenStatus } from "@point_of_sale/app/screens/payment_screen/payment_status/payment_status";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

patch(PaymentScreenStatus.prototype, {
    async onClickSplitAndPay() {
        const originOrder = this.order;
        const blockingReason = originOrder.splitPaymentBlockingReason;
        if (blockingReason) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Split and pay unavailable"),
                body: blockingReason,
            });
            return;
        }

        const shares = originOrder.computeSplitPaymentShares(originOrder.amountPaid);
        const floatingOrder = this.pos.addNewOrder({ floating_order_name: _t("Split Payment") });
        originOrder.prepareSplitPaymentOrder(floatingOrder);
        for (const { baseLine, extraTaxData } of shares) {
            await this.pos.addSplitPaymentLine(floatingOrder, baseLine, extraTaxData);
        }
        originOrder.transferPaymentLinesTo(floatingOrder);
        floatingOrder.split_origin_order_uuid = originOrder.uuid;

        const accepted = await this.pos.validateOrder({ order: floatingOrder });
        if (!accepted) {
            this.cancelSplitPayment(originOrder, floatingOrder);
            this.pos.notification.add(
                _t("Split and pay cancelled: the payment has been kept on the order."),
                { type: "warning" }
            );
        }
    },

    cancelSplitPayment(originOrder, floatingOrder) {
        floatingOrder.transferPaymentLinesTo(originOrder);
        this.pos.setOrder(originOrder);
        this.pos.removeOrder(floatingOrder, false);
    },

    get isSplitAndPayVisible() {
        return this.pos.config.module_pos_restaurant && this.order.remainingDueAmount > 0;
    },

    get isSplitAndPayDisabled() {
        const order = this.order;
        const hasValidatedPartialPayment =
            order.currency.isPositive(order.amountPaid) &&
            order.currency.isPositive(order.totalDue - order.amountPaid);
        const hasPaymentInProgress = order.payment_ids.some((payment) => !payment.isDone());
        return !hasValidatedPartialPayment || hasPaymentInProgress;
    },
});
