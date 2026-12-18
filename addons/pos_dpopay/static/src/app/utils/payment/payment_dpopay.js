import { registry } from "@web/core/registry";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { isNull } from "@web/views/utils";

const POLLING_REQUEST_MS = 3 * 1000; // 3 seconds
const CANCEL_REQUEST_TIME_LIMIT_MS = 3 * 60 * 1000; // 3 minutes
const WAIT_BEFORE_RESULT_FETCH = 3 * 1000; // 3 seconds
const { DateTime } = luxon;

export class PaymentDPOPay extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.pollingTimeout = null;
        this.inactivityTimeout = null;
        this.paymentStopped = false;
        this.pollingInProgress = false;
        this.toAlphanumeric = (str) => str.replace(/[^a-zA-Z0-9]/g, "");
    }

    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        return this._processPaymentRequest(line);
    }

    async sendPaymentCancel(line) {
        await super.sendPaymentCancel(...arguments);
        return this._cancelPaymentRequest({ sourceId: line.transaction_id }, line);
    }

    async _processPaymentRequest(paymentLine) {
        const order = paymentLine.pos_order_id;
        if (paymentLine.amount <= 0) {
            this.showPaymentError(_t("Transaction amount must be greater than zero."), {
                line: paymentLine,
            });
            return false;
        }

        const isReady = await this._checkTerminalStatus(paymentLine);

        if (!isReady) {
            return false;
        }

        if (paymentLine.transaction_id) {
            // Possible return values: true, false, null
            const recoveryStatus = await this._attemptTransactionRecovery(paymentLine);

            //  null  → API call failed or could not retrieve transaction status
            if (isNull(recoveryStatus)) {
                return false;
            }

            if (recoveryStatus) {
                return true;
            }
        }

        const configPrefix = this.toAlphanumeric(this.pos.config.name).slice(0, 4);
        const orderUuidSuffix = this.toAlphanumeric(order.uuid).slice(-5);
        const randomUuidSuffix = this.toAlphanumeric(crypto.randomUUID()).slice(
            -(15 - (configPrefix.length + orderUuidSuffix.length))
        );
        paymentLine.transaction_id = configPrefix + orderUuidSuffix + randomUuidSuffix;

        const currency = paymentLine.pos_order_id.currency;
        const data = {
            currency: currency.iso_numeric.toString(),
            amount: Math.round(
                paymentLine.amount * Math.pow(10, currency.decimal_places)
            ).toString(), // Convert amount to smallest currency unit
            sourceId: paymentLine.transaction_id,
        };

        const response = await this._callDpoPayMakeRequest(data, "start-transaction", paymentLine);
        return await this._makePaymentRequestHandler(response, paymentLine);
    }

    async _makePaymentRequestHandler(response, line) {
        if (!response || response.errorMessage) {
            this._handleError(
                line,
                response,
                _t("Unable to initiate DPO payment. Please try again.")
            );
            return false;
        }
        this.pollingInProgress = true;
        line.setPaymentStatus("waitingCard");
        return await this._waitForPaymentToConfirm(line);
    }

    async _waitForPaymentToConfirm(paymentLine) {
        if (paymentLine.payment_status === "retry") {
            return false;
        }

        const data = { sourceId: paymentLine.transaction_id };
        this._stopPendingPayment().then(() => (this.paymentStopped = true));

        const dpopayFetchPaymentStatus = async (resolve, reject) => {
            clearTimeout(this.pollingTimeout);

            if (!paymentLine.isProcessing()) {
                this._removePaymentHandler();
                this.isPolling = false;
                return;
            }

            if (this.paymentStopped) {
                await this._cancelPaymentRequest(data, paymentLine);
                if (paymentLine.getPaymentStatus() !== "force_done") {
                    paymentLine.setPaymentStatus("retry");
                }
                this._removePaymentHandler();
                return resolve(false);
            }

            if (paymentLine.payment_status === "retry") {
                return resolve(false);
            }

            const response = await this._callDpoPayMakeRequest(data, "get-status", paymentLine);
            return this._paymentStatusRequestHandler(
                response,
                paymentLine,
                dpopayFetchPaymentStatus,
                resolve,
                reject
            );
        };

        this.isPolling = true;
        return new Promise(dpopayFetchPaymentStatus).finally(() => (this.isPolling = false));
    }

    async _attemptTransactionRecovery(paymentLine) {
        const data = { sourceId: paymentLine.transaction_id };

        const statusResponse = await this._callDpoPayMakeRequest(data, "get-status", paymentLine);
        if (!statusResponse || statusResponse.errorMessage) {
            if (statusResponse?.errorMessage === "Transaction not found") {
                return false;
            }
            this._handleError(
                paymentLine,
                statusResponse,
                _t("Failed to retrieve payment status.")
            );
            return null;
        }
        if (!statusResponse.success) {
            return false;
        }

        const resultResponse = await this._callDpoPayMakeRequest(data, "get-result", paymentLine);
        if (!resultResponse || resultResponse.errorMessage) {
            this._handleError(
                paymentLine,
                resultResponse,
                _t("Failed to fetch last transaction result.")
            );
            return null;
        }
        if (!resultResponse.success) {
            return false;
        }

        this._saveTransactionResult(paymentLine, resultResponse);
        return true;
    }

    async _checkTerminalStatus(line) {
        const response = await this._callDpoPayMakeRequest({}, "get-status", line);

        if (!response || response.errorMessage) {
            this._handleError(line, response, _t("Unable to reach DPO Pay terminal."));
            return false;
        }

        if (response.displayText === "NO TXN / SYSTEM IDLE") {
            return true;
        }

        return false;
    }

    async _paymentStatusRequestHandler(response, line, callBack, resolve, reject) {
        if (!response || response.errorMessage) {
            this._handleError(line, response, _t("Failed to retrieve payment status."));
            return resolve(false);
        }

        if (response.offline) {
            this._handleError(line, response, _t("DPO Pay terminal is currently offline."));
            return resolve(false);
        }

        if (response.declined) {
            this._handleError(line, response, _t("Payment is declined by DPO Pay."));
            return resolve(false);
        }

        if (response.complete && !response.success) {
            this._handleError(line, response, _t("Payment is unsuccessful."));
            return resolve(false);
        }

        if (response.complete) {
            // Wait 3 seconds for DPO Pay to finalize the payment result.
            await new Promise((resolve) => setTimeout(resolve, WAIT_BEFORE_RESULT_FETCH));

            const resp = await this._callDpoPayMakeRequest(
                { sourceId: response.sourceid },
                "get-result",
                line
            );

            if (!resp?.success) {
                this._handleError(line, resp, _t("Failed to retrieve transaction result."));
                return resolve(false);
            }
            this._saveTransactionResult(line, resp);
            return resolve(response);
        }

        this.pollingTimeout = setTimeout(callBack, POLLING_REQUEST_MS, resolve, reject);
    }

    async _saveTransactionResult(line, data) {
        const paymentMode = data.dataMap?.MNO;
        const updatedData = {
            payment_method_issuer_bank: data["Acquirer Name"],
            payment_method_authcode: data["authCode"],
            cardholder_name: data["CardHolderName"],
            card_no: data["panMasked"]?.slice(-4),
            card_brand: data["cardType"],
            payment_method_payment_mode: paymentMode ? `${paymentMode} Mobile Money` : "CARD",
            dpopay_rrn: data["rrn"],
            payment_date: this._getPaymentDate(data["TransactionDate"], data["TransactionTime"]),
        };

        if (data.dataMap) {
            updatedData.dpopay_transaction_ref = data.dataMap["Transaction Ref"];
            updatedData.dpopay_mobile_money_phone = data.dataMap["Phone Number"]?.slice(-4);
        }

        line.update(updatedData);
        this._removePaymentHandler();
    }

    async _cancelPaymentRequest(data, line) {
        const response = await this._callDpoPayMakeRequest(data, "cancel-transaction", line);
        return await this._paymentCancelRequestHandler(response, line);
    }

    async _paymentCancelRequestHandler(response, line) {
        if (response?.responseCode) {
            this._removePaymentHandler();
            return true;
        }

        if (response) {
            this.showPaymentError(response.errorMessage ?? _t("Failed to cancel payment."), {
                line,
            });
        }
        return !this.pollingInProgress;
    }

    async _callDpoPayMakeRequest(data, action, line) {
        try {
            return await this.pos.data.call("pos.payment.method", "send_dpopay_request", [
                [this.payment_method_id.id],
                data,
                action,
            ]);
        } catch (error) {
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
        }
    }

    _getPaymentDate(dateString, timeString) {
        return serializeDateTime(
            DateTime.fromFormat(`${dateString} ${timeString}`, "dd/MM/yyyy HH:mm")
        );
    }

    _handleError(line, response, fallbackMessage) {
        if (line.getPaymentStatus() !== "force_done") {
            line.setPaymentStatus("retry");
        }

        this._removePaymentHandler();
        if (response) {
            this.showPaymentError(response.errorMessage ?? fallbackMessage, { line });
        }
    }

    get paymentErrorTitle() {
        return _t("Dpo Pay Error");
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
        this.paymentStopped = false;
        this.pollingInProgress = false;
    }
}

registry.category("pos_payment_providers").add("dpopay", PaymentDPOPay);
