/* global Sha1 */

import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { serializeDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { ConnectionLostError } from "@web/core/network/rpc";

const REQUEST_TIMEOUT = 10000;
const { DateTime } = luxon;

export class PaymentRazorpay extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.pollingTimeout = null;
        this.inactivityTimeout = null;
        this.queued = false;
        this.payment_stopped = false;
    }

    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        return this._processRazorpay(line.uuid);
    }

    async sendPaymentCancel(line) {
        await super.sendPaymentCancel(...arguments);
        return this._razorpayCancel(line);
    }

    _callRazorpay(data, action, line) {
        return this.orm.silent
            .call("pos.payment.method", action, [[this.payment_method_id.id], data])
            .catch((error) => this._handleOdooConnectionFailure(error, line));
    }

    _handleOdooConnectionFailure(data = {}, line) {
        const connectionLost = data instanceof ConnectionLostError;
        line?.setPaymentStatus(connectionLost ? "force_done" : "retry");
        const connectionMessage = _t(
            "Could not connect to the Odoo server, please check your internet connection and try again."
        );
        this.showPaymentError(
            connectionLost
                ? connectionMessage
                : data.data?.message || data.message || connectionMessage,
            { line }
        );

        return Promise.reject(data); // prevent subsequent onFullFilled's from being called
    }

    /**
     * This method handles the response that comes from Razorpay
     * when we make a request for payment/cancel.
     */
    _razorpayHandleResponse(response, line) {
        if (response.error) {
            line.setPaymentStatus("retry");
            this.payment_stopped
                ? this.showPaymentError(_t("Transaction failed due to inactivity"), { line })
                : this.showPaymentError(response.error, { line });
            this._removePaymentHandler();
            return Promise.resolve(false);
        }
        line.setPaymentStatus("waitingCard");
        line.razorpay_p2p_request_id = response.p2pRequestId;
        return this._waitForPaymentConfirmation(line);
    }

    _razorpayCancel(line) {
        const data = { p2pRequestId: line.razorpay_p2p_request_id };
        return this._callRazorpay(data, "razorpay_cancel_payment_request", line).then((data) => {
            // This proficiently tackles scenarios where payment initiation is in progress and close to the completion phase
            if (data.errorMessage) {
                this.showPaymentError(data.errorMessage, { line });
                return Promise.resolve(false);
            }
            this._razorpayHandleResponse(data, line);
            return Promise.resolve(true);
        });
    }

    _razorpayHandleRefundResponse(response, paymentLine) {
        if (response?.error) {
            paymentLine.setPaymentStatus("retry");
            this.showPaymentError(response.error, { line: paymentLine });
            this._removePaymentHandler();
            return false;
        }
        const resultCode = response?.status;
        if (
            resultCode === "REFUNDED" &&
            response?.externalRefNumber !== paymentLine.payment_ref_no
        ) {
            return this._razorpayHandleRefundResponse(
                { error: _t("Reference number mismatched") },
                paymentLine
            );
        } else if (resultCode === "REFUNDED" || resultCode === "VOIDED") {
            this._updatePaymentLine(paymentLine, response);
            paymentLine.payment_date = this._getPaymentDate(response?.postingDate - 19800000);
            paymentLine.setPaymentStatus("done");
            this._removePaymentHandler();
        }
        return Promise.resolve(true);
    }

    _updatePaymentLine(paymentLine, response) {
        paymentLine.update({
            payment_method_authcode: response?.authCode,
            card_no: response?.cardLastFourDigit || "",
            payment_method_issuer_bank: response?.acquirerCode,
            payment_method_payment_mode: response?.paymentMode,
            card_type: response?.paymentCardType,
            card_brand: response?.paymentCardBrand || "",
            cardholder_name: response?.nameOnCard?.replace("/", ""),
            razorpay_reverse_ref_no: response?.reverseReferenceNumber,
            transaction_id: response?.txnId,
            payment_ref_no: response?.externalRefNumber,
        });
    }

    async _processRazorpay(cid) {
        const line = this.pos.models["pos.payment"].getBy("uuid", cid);
        const order = line.pos_order_id;

        if (line.amount < 0 && !order.isRefund) {
            this.showPaymentError(_t("Cannot process transactions with negative amount."), {
                line,
            });
            return Promise.resolve();
        }

        const sequenceNumber = order.payment_ids.filter(
            (pi) => pi.payment_method_id.payment_provider === "razorpay"
        ).length;
        const referenceId = Sha1.hash(
            `${this.pos.config.id}/${order.uuid}/${this.payment_method_id.id}/${this.pos.config.currency_id.name}/${line.amount}/${sequenceNumber}`
        );
        line.payment_ref_no = referenceId;
        if (order.isRefund) {
            line.setPaymentStatus("waitingCard");
            const data = {
                amount: Math.abs(line.amount),
                externalRefNumber: line.payment_ref_no,
                transaction_id: line?.uiState.transaction_id,
            };
            const response = await this._checkPaymentStatus(line);
            const paymentSettlementStatus = response?.settlementStatus;
            const paymentStatus = response?.status;
            if (paymentSettlementStatus === "SETTLED" && paymentStatus === "AUTHORIZED") {
                data.refund_type = "refund";
            } else if (paymentSettlementStatus === "PENDING" && paymentStatus === "AUTHORIZED") {
                const refundedPaymentLine =
                    order.lines[0].refunded_orderline_id.order_id.payment_ids.find(
                        (pi) => pi.transaction_id === line.uiState.transaction_id
                    );
                if (Math.abs(line.amount) < refundedPaymentLine.amount) {
                    this.showPaymentError(
                        _t(
                            "A partial refund is not allowed because the transaction has not yet been settled."
                        ),
                        { line }
                    );
                    return false;
                }
                data.refund_type = "void";
            } else if (paymentSettlementStatus === "SETTLED" && paymentStatus === "VOIDED") {
                this.showPaymentError(
                    _t(
                        "Related transaction has already been voided. Please try using another payment method."
                    ),
                    { line }
                );
                return false;
            } else if (
                paymentSettlementStatus === "SETTLED" &&
                paymentStatus === "AUTHORIZED_REFUNDED"
            ) {
                this.showPaymentError(
                    _t(
                        "Related transaction has already been Refunded. Please try using another payment method."
                    ),
                    { line }
                );
                return false;
            } else {
                return false;
            }
            return this._callRazorpay(data, "razorpay_make_refund_request", line).then((data) =>
                this._razorpayHandleRefundResponse(data, line)
            );
        } else {
            const data = {
                amount: line.amount,
                referenceId: line.payment_ref_no,
            };
            return this._callRazorpay(data, "razorpay_make_payment_request", line).then((data) =>
                this._razorpayHandleResponse(data, line)
            );
        }
    }

    /**
     * This method verifies the card payment before processing.
     * If the payment is settled, we will proceed with the refund; otherwise, we will void it.
     */
    async _checkPaymentStatus(line) {
        const data = { p2pRequestId: line?.uiState.razorpay_p2p_request_id };
        const response = await this._callRazorpay(data, "razorpay_fetch_payment_status", line);
        return response;
    }

    /**
     * Polling
     * This method calls and handles the razorpay status response
     * calls every 10 sec until payment is not resolved.
     */

    async _waitForPaymentConfirmation(paymentLine) {
        if (!paymentLine || paymentLine.payment_status == "retry") {
            return false;
        }
        const data = { p2pRequestId: paymentLine?.razorpay_p2p_request_id };
        this._stopPendingPayment().then(() => (this.payment_stopped = true));
        const razorpayFetchPaymentStatus = async (resolve, reject) => {
            //Clear previous timeout before setting a new one
            clearTimeout(this.pollingTimeout);

            if (!paymentLine.isProcessing()) {
                this._removePaymentHandler();
                this.isPolling = false;
                return;
            }

            //Within 90 seconds, inactivity will result in transaction cancellation and payment termination.
            if (this.payment_stopped) {
                try {
                    await this._razorpayCancel(paymentLine);
                } catch {
                    // Already reported by _handleOdooConnectionFailure
                }
                if (paymentLine.getPaymentStatus() !== "force_done") {
                    paymentLine.setPaymentStatus("retry");
                }
                this.payment_stopped = false;
                return resolve(false);
            }

            let response;
            try {
                response = await this._callRazorpay(
                    data,
                    "razorpay_fetch_payment_status",
                    paymentLine
                );
            } catch {
                this._removePaymentHandler();
                return resolve(false);
            }
            if (response.error) {
                return resolve(await this._razorpayHandleResponse(response, paymentLine));
            }

            const resultCode = response?.status;

            if (resultCode === "QUEUED" && this.queued === false) {
                this.showPaymentError(
                    _t(
                        "Payment has been queued. You may choose to wait for the payment to initiate on terminal or proceed to cancel this transaction"
                    )
                );
                this.queued = true;
            }
            if (
                resultCode === "AUTHORIZED" &&
                response?.externalRefNumber !== paymentLine.payment_ref_no
            ) {
                return resolve(
                    await this._razorpayHandleResponse(
                        { error: _t("Reference number mismatched") },
                        paymentLine
                    )
                );
            } else if (resultCode === "AUTHORIZED") {
                this._updatePaymentLine(paymentLine, response);
                paymentLine.razorpay_p2p_request_id = response?.p2pRequestId;
                // `createdTime` is provided in milliseconds in local GMT+5.5 timezone.
                // Thus, we need to subtract 19800000 to get the correct time in milliseconds.
                paymentLine.payment_date = this._getPaymentDate(response?.createdTime - 19800000);
                this._removePaymentHandler();
                return resolve(response);
            } else {
                this.pollingTimeout = setTimeout(
                    razorpayFetchPaymentStatus,
                    REQUEST_TIMEOUT,
                    resolve,
                    reject
                );
            }
        };
        this.isPolling = true;
        return new Promise(razorpayFetchPaymentStatus).finally(() => (this.isPolling = false));
    }

    _getPaymentDate(timeMillis) {
        const utcDate = timeMillis
            ? DateTime.fromMillis(timeMillis, { zone: "utc" })
            : DateTime.now();
        return serializeDateTime(utcDate);
    }

    _stopPendingPayment() {
        return new Promise((resolve) => (this.inactivityTimeout = setTimeout(resolve, 90000)));
    }

    _removePaymentHandler(payment_data) {
        clearTimeout(this.pollingTimeout);
        clearTimeout(this.inactivityTimeout);
        this.queued = this.payment_stopped = false;
    }

    get paymentErrorTitle() {
        return _t("Razorpay Error");
    }
}

registry.category("pos_payment_providers").add("razorpay", PaymentRazorpay);
