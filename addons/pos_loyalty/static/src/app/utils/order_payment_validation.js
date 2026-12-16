import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ConnectionLostError } from "@web/core/network/rpc";

patch(OrderPaymentValidation.prototype, {
    async isOrderValid() {
        const error = this.order.getLoyaltyCardPaymentError();
        if (error) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Invalid gift card or eWallet payment"),
                body: error,
            });
            return false;
        }
        if (this.pos.data.network.offline && this.hasLoyaltyCardPayment) {
            this.showLoyaltyCardPaymentOfflineError();
            return false;
        }
        return super.isOrderValid(...arguments);
    },
    get hasLoyaltyCardPayment() {
        return this.paymentLines.some((payment) => payment.payment_method_id.isLoyaltyCardPayment);
    },
    showLoyaltyCardPaymentOfflineError() {
        this.pos.dialog.add(AlertDialog, {
            title: _t("No connection"),
            body: _t(
                "Gift cards and eWallets need a connection to the server to validate the order."
            ),
        });
    },
    async finalizeValidation() {
        // Restored by handleValidationError when card payments can't reach the server
        const order = this.order;
        this.orderBeforeValidation = {
            state: order.state,
            date_order: order.date_order,
            source: order.source,
            wasPending:
                this.pos.pendingOrder.create.has(order.id) ||
                this.pos.pendingOrder.write.has(order.id),
        };
        const result = await super.finalizeValidation(...arguments);
        if (result !== false && this.order.finalized && this.order.isSynced) {
            await this.printGiftCardReports();
        }
        return result;
    },
    /**
     * A card is debited when the order syncs: never queue the order offline, else the debit could
     * fail after the customer left. Undo what `finalizeValidation` did before the sync instead.
     */
    handleValidationError(error) {
        if (
            !(error instanceof ConnectionLostError) ||
            !this.hasLoyaltyCardPayment ||
            !this.order.isUnsyncedPaid
        ) {
            return super.handleValidationError(...arguments);
        }
        const { wasPending, ...values } = this.orderBeforeValidation;
        Object.assign(this.order, values);
        if (!wasPending) {
            this.pos.removePendingOrder(this.order);
        }
        this.pos.data.localUnsyncedPaidOrderUuids().delete(this.order.uuid);
        this.showLoyaltyCardPaymentOfflineError();
        this.pos.navigate("PaymentScreen", { orderUuid: this.order.uuid });
        return error;
    },
    /**
     * Print the PDF report (code/barcode) of the gift cards of this order that keep a balance:
     * the cards it sold or credited, and the cards that paid it.
     * `pos.order.read_pos_data` stamps the report action id on each of these cards as
     * `_pos_report_print_id`, so we can group the cards by report after the order syncs.
     */
    async printGiftCardReports() {
        const cards = new Set([
            ...this.order.getOrderlines().map((line) => line.card_id),
            ...this.order.payment_ids.map((payment) => payment.loyalty_card_id),
        ]);
        const reports = {};
        for (const card of cards) {
            const reportId = card?.raw?._pos_report_print_id;
            if (reportId) {
                (reports[reportId] ??= []).push(card.id);
            }
        }
        for (const [reportId, cardIds] of Object.entries(reports)) {
            try {
                await this.pos.env.services.report.doAction(Number(reportId), cardIds);
            } catch {
                // A failed print must not roll back an already-validated order.
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Gift card printing failed"),
                    body: _t("The gift card could not be printed. Reprint it from the order."),
                });
            }
        }
    },
});
