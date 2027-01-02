import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { serializeDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";

const REQUEST_TIMEOUT_MS = 5000;
const CANCEL_REQUEST_TIME_LIMIT_MS = 125000;
const { DateTime } = luxon;

export class PaymentPineLabs extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.pollingTimeout = null;
        this.inactivityTimeout = null;
        this.payment_stopped = false;
    }

    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        return this._processPineLabs(line);
    }

    async sendPaymentCancel(line) {
        await super.sendPaymentCancel(...arguments);
        return this._pineLabsCancel(line);
    }

    _callPineLabs(data, action, line) {
        return this.pos.data
            .call("pos.payment.method", action, [[this.payment_method_id.id], data])
            .catch((error) => {
                if (error instanceof ConnectionLostError) {
                    line.setPaymentStatus("force_done");
                    this.showPaymentError(
                        _t(
                            "Could not connect to the Odoo server, please check your internet connection and try again."
                        ),
                        { line }
                    );
                } else if (error instanceof RPCError) {
                    this.showPaymentError(error.data?.message || error.message, { line });
                } else {
                    throw error;
                }
            });
    }

    /**
     * Handles the response from Pine Labs for a make payment request.
     * @param {Object} response - The response received from Pine Labs.
     * @param {Object} line - The payment line of the payment.
     * @returns {Promise<Object|boolean>} - Resolves when the payment confirmation process completes.
     */
    async _makePaymentRequestHandler(response, line) {
        if (!response || response.error) {
            if (line.getPaymentStatus() !== "force_done") {
                line.setPaymentStatus("retry");
            }
            if (response) {
                this.showPaymentError(response.error, { line });
            }
            return false;
        }

        line.setPaymentStatus("waitingCard");
        line.update({ pine_labs_plutus_transaction_ref: response.plutusTransactionReferenceID });
        return await this._waitForPaymentToConfirm(line);
    }
    /**
     * Handles the response from Pine Labs for a payment status request.
     * @param {Object} response - The response received from Pine Labs.
     * @param {Object} line - The payment line of the payment.
     * @param {Function} callBack - The function to call for retrying the status request.
     * @param {Function} resolve - The function to resolve the promise.
     * @param {Function} reject - The function to reject the promise.
     * @returns {Promise<Object|boolean>} - Resolves with the response object on success, otherwise `false`.
     */
    _paymentStatusRequestHandler(response, line, callBack, resolve, reject) {
        if (!response || response.error) {
            if (line.getPaymentStatus() !== "force_done") {
                line.setPaymentStatus("retry");
            }
            this._removePaymentHandler();
            if (response) {
                this.showPaymentError(response.error, { line });
            }
            return resolve(false);
        }
        const resultStatus = response?.status;
        if (resultStatus === "TXN UPLOADED") {
            this.pollingTimeout = setTimeout(callBack, REQUEST_TIMEOUT_MS, resolve, reject);
            return;
        } else if (
            resultStatus === "TXN APPROVED" &&
            response?.plutusTransactionReferenceID !==
                parseInt(line.pine_labs_plutus_transaction_ref)
        ) {
            line.setPaymentStatus("retry");
            this.showPaymentError(_t("Reference number mismatched"), { line });
            this._removePaymentHandler();
            return resolve(false);
        } else if (resultStatus === "TXN APPROVED") {
            const data = response.data;
            line.update({
                payment_method_issuer_bank: data["Acquirer Name"],
                payment_method_authcode: data["ApprovalCode"],
                cardholder_name: data["Card Holder Name"],
                card_no: data["Card Number"]?.slice(-4) || "",
                card_brand: data["Card Type"],
                payment_method_payment_mode: data["PaymentMode"],
                transaction_id: data["TransactionLogId"],
                payment_date: this._getPaymentDate(
                    data["Transaction Date"],
                    data["Transaction Time"]
                ),
            });
            this._removePaymentHandler();
            return resolve(response);
        }
    }
    /**
     * Handles the response from Pine Labs for a payment cancellation request.
     * @param {Object} response - The response received from Pine Labs.
     * @param {Object} line - The payment line of the payment.
     * @returns {boolean} - Returns `true` if a notification is processed, otherwise `false`.
     */
    _paymentCancelRequestHandler(response, line) {
        if (!response || response.error) {
            if (response) {
                this.showPaymentError(response.error, { line });
            }
            return false;
        } else if (response.notification) {
            if (!line.isProcessing()) {
                // This can happen if the payment line was processed or reset
                // while waiting for the cancellation response from Pine Labs
                this._removePaymentHandler();
                return false;
            }
            line.setPaymentStatus("retry");
            if (this.payment_stopped) {
                this.showPaymentError(_t("Transaction failed due to inactivity"), { line });
            } else {
                this.pos.notification.add(response.notification, {
                    type: "warning",
                    sticky: false,
                });
            }
            this._removePaymentHandler();
            return true;
        } else {
            return false;
        }
    }

    async _pineLabsCancel(paymentLine) {
        const data = {
            plutusTransactionReferenceID: paymentLine.pine_labs_plutus_transaction_ref,
            amount: paymentLine.amount * 100, // We need to provide the amount in paisa since Pine Labs processes amounts in paisa.
        };

        const response = await this._callPineLabs(
            data,
            "pine_labs_cancel_payment_request",
            paymentLine
        );

        return this._paymentCancelRequestHandler(response, paymentLine);
    }

    /**
     * This method processes order data and sends payment requests from POS to Pine Labs.
     */
    async _processPineLabs(paymentLine) {
        const order = paymentLine.pos_order_id;
        const sequenceNumber = order.payment_ids.filter(
            (pi) => pi.payment_method_id.payment_provider === "pine_labs"
        ).length;
        if (paymentLine.amount < 0) {
            this.showPaymentError(_t("Cannot process transactions with negative amount."), {
                line: paymentLine,
            });
            return false;
        }

        const referenceId = `${this.pos.config.id}/${order.uuid}/${this.payment_method_id.id}/${this.pos.config.currency_id.name}/${paymentLine.amount}/${sequenceNumber}`;
        paymentLine.update({
            payment_ref_no: referenceId,
        });

        // Assume that the Pine Labs terminal payment method is configured with INR (Indian Rupees) as the currency_id in the POS config.
        // The conversion rate between INR and paisa is set as 1 INR = 100 paisa.
        const data = {
            amount: paymentLine.amount * 100, // We need to provide the amount in paisa since Pine Labs processes amounts in paisa.
            transactionNumber: paymentLine.payment_ref_no,
            sequenceNumber: sequenceNumber, // In the case of multiple transactions for the same order, it is important to follow the correct sequence of transactions.
        };
        const response = await this._callPineLabs(
            data,
            "pine_labs_make_payment_request",
            paymentLine
        );
        return await this._makePaymentRequestHandler(response, paymentLine);
    }

    /**
     * This method waits for the payment to be confirmed by Pine Labs.
     * Also, this method uses polling to check the payment status..
     */
    async _waitForPaymentToConfirm(paymentLine) {
        if (
            paymentLine.payment_status == "retry" ||
            !paymentLine.pine_labs_plutus_transaction_ref
        ) {
            return false;
        }
        const data = {
            plutusTransactionReferenceID: paymentLine.pine_labs_plutus_transaction_ref,
        };
        this._stopPendingPayment().then(() => (this.payment_stopped = true));
        const pineLabsFetchPaymentStatus = async (resolve, reject) => {
            //Clear the previous timeout before setting a new one
            clearTimeout(this.pollingTimeout);

            if (!paymentLine.isProcessing()) {
                this._removePaymentHandler();
                this.isPolling = false;
                return;
            }

            if (this.payment_stopped) {
                await this._pineLabsCancel(paymentLine);
                if (paymentLine.getPaymentStatus() !== "force_done") {
                    paymentLine.setPaymentStatus("retry");
                }
                this.payment_stopped = false;
                return resolve(false);
            }

            if (paymentLine.payment_status == "retry") {
                return resolve(false);
            }
            const response = await this._callPineLabs(
                data,
                "pine_labs_fetch_payment_status",
                paymentLine
            );
            return this._paymentStatusRequestHandler(
                response,
                paymentLine,
                pineLabsFetchPaymentStatus,
                resolve,
                reject
            );
        };
        this.isPolling = true;
        return new Promise(pineLabsFetchPaymentStatus).finally(() => (this.isPolling = false));
    }

    _getPaymentDate(dateString, timeString) {
        // The dateString value appears as `03122024`, while the timeString value appears as `063515`.
        const localDate = DateTime.fromFormat(`${dateString} ${timeString}`, "ddMMyyyy HHmmss");
        return serializeDateTime(localDate);
    }

    _stopPendingPayment() {
        return new Promise(
            (resolve) =>
                (this.inactivityTimeout = setTimeout(resolve, CANCEL_REQUEST_TIME_LIMIT_MS))
        );
    }

    _removePaymentHandler() {
        clearTimeout(this.pollingTimeout);
        clearTimeout(this.inactivityTimeout);
        this.payment_stopped = false;
    }

    get paymentErrorTitle() {
        return _t("Pine Labs Error");
    }
}

registry.category("pos_payment_providers").add("pine_labs", PaymentPineLabs);
