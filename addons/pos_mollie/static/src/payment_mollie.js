import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { registry } from "@web/core/registry";

export class PaymentMollie extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.paymentLineResolvers = {};

        this.connectWebSocket("MOLLIE_PAYMENT_STATUS", (payload) => {
            const paymentLine = this.pos.models["pos.payment"].find(
                (line) => line.transaction_id === payload.payment_id
            );

            if (
                paymentLine &&
                !paymentLine.isDone() &&
                paymentLine.getPaymentStatus() !== "retry"
            ) {
                paymentLine.payment_method_id.payment_interface.handleMollieStatusResponse(
                    paymentLine,
                    payload
                );
            }
        });
    }

    async sendPaymentRequest(line) {
        if (line.amount < 0) {
            const originalPaymentId = this._findOriginalPaymentId(line);
            if (!originalPaymentId) {
                this._showMollieError(
                    _t("You can only refund an order that was paid for with Mollie."),
                    line
                );
                return false;
            }

            return this._createMollieRefund(line, originalPaymentId);
        }

        return this._createMolliePayment(line);
    }

    async sendPaymentCancel(line) {
        try {
            await this.callPaymentMethod("mollie_cancel_payment", [
                this.payment_method_id.id,
                line.transaction_id,
                this.pos.session.id,
            ]);
            return true;
        } catch (error) {
            // If terminal payments can't be cancelled check the status
            const status = await this.callPaymentMethod("mollie_get_payment", [
                this.payment_method_id.id,
                line.transaction_id,
            ]).then(
                (result) => result.status,
                () => null
            );
            if (["canceled", "failed", "expired"].includes(status)) {
                return true;
            }
            this._showMollieError(error, line);
            if (status && !this.paymentLineResolvers[line.uuid]) {
                this._waitForPaymentConfirmation(line).then((isSuccessful) =>
                    this.handleLostPaymentResponse(line, isSuccessful)
                );
            }
            return false;
        }
    }

    async _createMolliePayment(paymentLine) {
        try {
            const data = await this.callPaymentMethod("mollie_create_payment", [
                this.payment_method_id.id,
                paymentLine.amount,
                paymentLine.uuid,
                this.pos.session.id,
            ]);
            if (!["open", "pending"].includes(data.status)) {
                this._showMollieError(
                    _t("Failed to initiate payment: %s", data.status),
                    paymentLine
                );
                return false;
            }

            // In test mode, the terminal is simulated using a popup
            if (data.test_terminal_url) {
                browser.open(data.test_terminal_url, "_blank");
            }

            paymentLine.transaction_id = data.payment_id;
            await this.pos.data.synchronizeLocalDataInIndexedDB();
            return this._waitForPaymentConfirmation(paymentLine);
        } catch (error) {
            this._showMollieError(error, paymentLine);
            return false;
        }
    }

    async _createMollieRefund(refundPaymentLine, originalPaymentId) {
        try {
            const data = await this.callPaymentMethod("mollie_create_refund", [
                this.payment_method_id.id,
                originalPaymentId,
                Math.abs(refundPaymentLine.amount),
                refundPaymentLine.uuid,
                this.pos.session.id,
            ]);

            if (!["queued", "pending"].includes(data.status)) {
                this._showMollieError(
                    _t("Failed to initiate refund: %s", data.status),
                    refundPaymentLine
                );
                return false;
            }

            refundPaymentLine.transaction_id = data.payment_id;
            return true;
        } catch (error) {
            this._showMollieError(error, refundPaymentLine);
            return false;
        }
    }

    _findOriginalPaymentId(refundPaymentLine) {
        const currentOrder = refundPaymentLine.pos_order_id;
        const orderToRefund = currentOrder.lines[0]?.refunded_orderline_id?.order_id;
        if (!orderToRefund) {
            return null;
        }

        const amountDue = Math.abs(currentOrder.remainingDue);
        const matchedPaymentLine = orderToRefund.payment_ids.find(
            (line) =>
                line.payment_method_id.payment_provider === "mollie" && line.amount <= amountDue
        );

        return matchedPaymentLine?.transaction_id ?? null;
    }

    _waitForPaymentConfirmation(paymentLine) {
        const { promise, resolve } = Promise.withResolvers();
        const transactionId = paymentLine.transaction_id;
        this.paymentLineResolvers[paymentLine.uuid] = resolve;
        let connectionLost = false;

        const intervalId = setInterval(async () => {
            const isPaymentStillValid = () =>
                this.paymentLineResolvers[paymentLine.uuid] &&
                transactionId === paymentLine.transaction_id;
            if (!isPaymentStillValid()) {
                clearInterval(intervalId);
                return;
            }

            try {
                const result = await this.callPaymentMethod("mollie_get_payment", [
                    this.payment_method_id.id,
                    transactionId,
                    this.pos.session.id,
                ]);
                connectionLost = false;
                if (!["open", "pending"].includes(result.status) && isPaymentStillValid()) {
                    clearInterval(intervalId);
                    this.handleMollieStatusResponse(paymentLine, {
                        status: result.status,
                        card_no: result.details?.cardNumber,
                        card_type: result.details?.cardFunding,
                        card_brand: result.details?.cardLabel,
                        status_reason: result.statusReason,
                    });
                }
            } catch {
                if (!connectionLost) {
                    connectionLost = true;
                    this.notification.add(
                        _t(
                            "No internet connection. Waiting for recovery to confirm the payment..."
                        ),
                        { type: "warning" }
                    );
                }
            }
        }, 5000);

        return promise;
    }

    handleMollieStatusResponse(paymentLine, notification) {
        const isSuccessful = notification.status === "paid";

        if (isSuccessful) {
            paymentLine.card_no = notification.card_no;
            paymentLine.card_type = notification.card_type;
            paymentLine.card_brand = notification.card_brand;
        }

        if (notification.status === "failed") {
            this._showMollieError(
                notification.status_reason?.message ??
                    _t("The payment failed for an unknown reason."),
                paymentLine
            );
        }
        if (notification.status === "expired") {
            this._showMollieError(_t("The payment has timed out."), paymentLine);
        }

        const resolver = this.paymentLineResolvers?.[paymentLine.uuid];
        if (resolver) {
            this.paymentLineResolvers[paymentLine.uuid] = null;
            resolver(isSuccessful);
        } else {
            this.handleLostPaymentResponse(paymentLine, isSuccessful);
        }
    }

    _extractErrorMessage(error) {
        if (typeof error === "string") {
            return error;
        }
        if (error.name === "RPC_ERROR") {
            return error.data.message;
        }
        return error.message;
    }

    _showMollieError(error, line) {
        this.showPaymentError(this._extractErrorMessage(error), {
            title: _t("Mollie Error"),
            line,
        });
    }
}

registry.category("pos_payment_providers").add("mollie", PaymentMollie);
