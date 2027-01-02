import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { handleRPCError, offlineErrorHandler } from "@point_of_sale/app/utils/error_handlers";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { isNull } from "@web/views/utils";

const POLLING_REQUEST_MS = 3 * 1000; // 3 seconds
const CANCEL_REQUEST_TIME_LIMIT_MS = 3 * 60 * 1000; // 3 minutes
const WAIT_BEFORE_RESULT_FETCH = 3 * 1000; // 3 seconds
const MAX_TRANSIENT_STATUS_RETRIES = 5;
const { DateTime } = luxon;

export class PaymentDPOPay extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.pollingTimeout = null;
        this.inactivityTimeout = null;
        this.paymentStopped = false;
        this.pollingInProgress = false;
        this.cancelAttempt = false;
        this.transientErrorCount = 0;
        this.toAlphanumeric = (str) => str.replace(/[^a-zA-Z0-9]/g, "");
    }

    sendPaymentRequest(cid) {
        super.sendPaymentRequest(cid);
        return this._processPaymentRequest();
    }

    sendPaymentCancel(order, cid) {
        super.sendPaymentCancel(order, cid);
        const line = order.getSelectedPaymentline();
        return this._cancelPaymentRequest({
            sourceId: line?.transaction_id,
        });
    }

    async _processPaymentRequest() {
        const order = this.pos.getOrder();
        const paymentLine = order.getSelectedPaymentline();
        if (paymentLine.amount <= 0) {
            this._handleError(undefined, _t("Transaction amount must be greater than zero."));
            return false;
        }

        // recover existing transaction before checking idle terminal status,
        // because an in-progress Mobile Money push payment or terminal prompt is tied to this transaction_id
        if (paymentLine.transaction_id) {
            // Possible return values: true (completed, false (failed/not found), null(aborted/error)
            const recoveryStatus = await this._attemptTransactionRecovery(paymentLine);
            if (isNull(recoveryStatus)) {
                return false;
            }
            if (recoveryStatus) {
                return true;
            }
        }

        const isReady = await this._checkTerminalStatus();
        if (!isReady) {
            return false;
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

        const response = await this._callDpoPayMakeRequest(data, "start-transaction");
        return await this._makePaymentRequestHandler(response);
    }

    async _makePaymentRequestHandler(response) {
        const line = this._pendingDPOPaymentLine();
        if (!response || response?.errorMessage || !line) {
            this._handleError(response, _t("Unable to initiate DPO payment. Please try again."));
            return false;
        }
        this.pollingInProgress = true;
        line.setPaymentStatus("waitingCard");
        return await this._waitForPaymentToConfirm(line);
    }

    async _waitForPaymentToConfirm(targetLine = null) {
        const paymentLine = targetLine || this.pos.getOrder()?.getSelectedPaymentline();
        if (!paymentLine || paymentLine.payment_status === "retry") {
            return false;
        }

        this.pollingInProgress = true;
        this.paymentStopped = false;
        this.cancelAttempt = false;
        this.transientErrorCount = 0;
        const data = { sourceId: paymentLine.transaction_id };
        clearTimeout(this.inactivityTimeout);
        this._stopPendingPayment();

        const dpopayFetchPaymentStatus = async (resolve, reject) => {
            clearTimeout(this.pollingTimeout);

            if (this.pos.router.state.current !== "PaymentScreen") {
                this._removePaymentHandler();
                return resolve(false);
            }

            if (["retry", "force_done"].includes(paymentLine.payment_status)) {
                this._removePaymentHandler();
                return resolve(false);
            }

            if (this.paymentStopped && !this.cancelAttempt) {
                this.cancelAttempt = true;
                const cancelled = await this._cancelPaymentRequest(data);
                if (cancelled) {
                    paymentLine.setPaymentStatus("retry");
                    return resolve(false);
                }
                // Cancelation rejected (e.g customer already completed payment)
                // check status once before stopping polling
            }

            const canRetryTransient =
                this.transientErrorCount < MAX_TRANSIENT_STATUS_RETRIES && !this.paymentStopped;
            const response = await this._callDpoPayMakeRequest(data, "get-status", {
                suppressForceDone: canRetryTransient,
            });

            return this._paymentStatusRequestHandler(
                response,
                dpopayFetchPaymentStatus,
                resolve,
                reject,
                paymentLine
            );
        };

        return new Promise(dpopayFetchPaymentStatus);
    }

    async _attemptTransactionRecovery(paymentLine) {
        const data = { sourceId: paymentLine.transaction_id };

        const statusResponse = await this._callDpoPayMakeRequest(data, "get-status");
        if (!statusResponse || statusResponse.errorMessage) {
            if (statusResponse?.errorMessage === "Transaction not found") {
                return false;
            }
            if (statusResponse) {
                this._handleError(statusResponse, _t("Failed to retrieve payment status."));
            }
            return null;
        }

        // Only allow generation a new transaction_id if the previous transaction failed
        if (
            statusResponse.declined ||
            statusResponse.offline ||
            (statusResponse.complete && !statusResponse.success)
        ) {
            return false;
        }

        // Transaction is still active/pending (e.g. Mobile Money prompt on customer's device):
        // resume polling the existing transaction_id instead of overwriting it.
        if (!statusResponse.complete) {
            this.pollingInProgress = true;
            paymentLine.setPaymentStatus("waitingCard");
            const confirmed = await this._waitForPaymentToConfirm(paymentLine);
            return confirmed ? true : null;
        }

        let resultResponse = await this._callDpoPayMakeRequest(data, "get-result");
        if (resultResponse?.isTransient) {
            await new Promise((r) => setTimeout(r, WAIT_BEFORE_RESULT_FETCH));
            resultResponse = await this._callDpoPayMakeRequest(data, "get-result");
        }
        if (!resultResponse || resultResponse.errorMessage) {
            if (resultResponse) {
                this._handleError(resultResponse, _t("Failed to fetch last transaction result."));
            }
            return null;
        }
        if (!resultResponse.success) {
            return false;
        }

        this._saveTransactionResult(paymentLine, resultResponse);
        return true;
    }

    async _checkTerminalStatus() {
        const response = await this._callDpoPayMakeRequest({}, "get-status");

        if (!response || response.errorMessage) {
            if (response) {
                this._handleError(response, _t("Unable to reach DPO Pay terminal."));
            }
            return false;
        }

        if (response.displayText === "NO TXN / SYSTEM IDLE") {
            return true;
        }

        this._handleError(
            response,
            _t(
                "DPO Pay terminal is busy (%s). Please wait or cancel on the terminal.",
                response.displayText || _t("In Progress")
            )
        );

        return false;
    }

    async _paymentStatusRequestHandler(response, callBack, resolve, reject, paymentLine = null) {
        const line = paymentLine || this.pos.getOrder()?.getSelectedPaymentline();

        if (!response || response?.errorMessage) {
            if (
                response?.isTransient &&
                this.transientErrorCount < MAX_TRANSIENT_STATUS_RETRIES &&
                !this.paymentStopped
            ) {
                this.transientErrorCount += 1;
                this.pollingTimeout = setTimeout(callBack, POLLING_REQUEST_MS, resolve, reject);
                return;
            }
            if (response) {
                this._handleError(
                    response,
                    _t("Failed to retrieve payment status."),
                    "retry",
                    line
                );
            } else {
                this._removePaymentHandler();
            }
            return resolve(false);
        }

        this.transientErrorCount = 0;

        if (response.offline) {
            this._handleError(
                response,
                _t("DPO Pay terminal is currently offline."),
                "retry",
                line
            );
            return resolve(false);
        }

        if (response.declined) {
            this._handleError(response, _t("Payment is declined by DPO Pay."), "retry", line);
            return resolve(false);
        }

        if (response.complete && !response.success) {
            this._handleError(response, _t("Payment is unsuccessful."), "retry", line);
            return resolve(false);
        }

        if (response.complete) {
            // Wait 3 seconds for DPO Pay to finalize the payment result.
            await new Promise((r) => setTimeout(r, WAIT_BEFORE_RESULT_FETCH));

            const sourceId = response.sourceid || response.sourceId || line?.transaction_id;
            let resp = await this._callDpoPayMakeRequest({ sourceId }, "get-result");
            if (resp?.isTransient) {
                await new Promise((r) => setTimeout(r, WAIT_BEFORE_RESULT_FETCH));
                resp = await this._callDpoPayMakeRequest({ sourceId }, "get-result");
            }

            if (!resp?.success) {
                if (resp) {
                    this._handleError(
                        resp,
                        _t("Failed to retrieve transaction result."),
                        "retry",
                        line
                    );
                } else {
                    this._removePaymentHandler();
                }
                return resolve(false);
            }
            this._saveTransactionResult(line, resp);
            return resolve(response);
        }

        if (this.paymentStopped) {
            if (!this.cancelAttempt) {
                this.pollingTimeout = setTimeout(callBack, 0, resolve, reject);
                return;
            }
            this._handleError(
                undefined,
                _t(
                    "Payment timed out and could not be cancelled automatically. Click Retry once the customer completes or cancels on their phone."
                ),
                "retry",
                line
            );
            return resolve(false);
        }

        this.pollingTimeout = setTimeout(callBack, POLLING_REQUEST_MS, resolve, reject);
    }

    async _saveTransactionResult(line, data) {
        let dataMap = data.dataMap;
        if (typeof dataMap === "string") {
            try {
                dataMap = JSON.parse(dataMap);
            } catch {
                dataMap = null;
            }
        }

        const isMomo = this.payment_method_id.dpopay_payment_mode === "momo";
        const paymentMode =
            dataMap?.MNO ||
            dataMap?.mno ||
            dataMap?.["Mobile Network Operator"] ||
            dataMap?.Operator;
        const transactionRef =
            dataMap?.["Transaction Ref"] ||
            dataMap?.["Transaction Reference"] ||
            dataMap?.["Reference Number"] ||
            dataMap?.["Receipt Number"] ||
            data?.["transactionRef"] ||
            data?.["Transaction Ref"];
        const mobilePhone =
            dataMap?.["Phone Number"] || dataMap?.["MSISDN"] || dataMap?.phoneNumber;
        const updatedData = {
            payment_method_issuer_bank: data["Acquirer Name"],
            payment_method_authcode: data["authCode"],
            cardholder_name: data["CardHolderName"],
            card_no: data["panMasked"]?.slice(-4),
            card_brand: data["cardType"],
            payment_method_payment_mode: paymentMode
                ? `${paymentMode} Mobile Money`
                : isMomo
                ? "Mobile Money"
                : "CARD",
            dpopay_rrn: data["rrn"],
            payment_date: this._getPaymentDate(data["TransactionDate"], data["TransactionTime"]),
        };

        if (transactionRef) {
            updatedData.dpopay_transaction_ref = transactionRef;
        }
        if (mobilePhone) {
            updatedData.dpopay_mobile_money_phone = String(mobilePhone).slice(-4);
        }

        if (line) {
            line.update(updatedData);
        }
        this._removePaymentHandler();
    }

    async _cancelPaymentRequest(data) {
        const response = await this._callDpoPayMakeRequest(data, "cancel-transaction");
        return await this._paymentCancelRequestHandler(response);
    }

    async _paymentCancelRequestHandler(response) {
        if (response?.responseCode) {
            this._removePaymentHandler();
            return true;
        }

        this._showAlert(response?.errorMessage ?? _t("Failed to cancel payment."));
        return !this.pollingInProgress;
    }

    async _callDpoPayMakeRequest(data, action, { suppressForceDone = false } = {}) {
        try {
            return await this.pos.data.call("pos.payment.method", "send_dpopay_request", [
                [this.payment_method_id.id],
                data,
                action,
            ]);
        } catch (error) {
            if (
                suppressForceDone &&
                (error instanceof ConnectionLostError || error instanceof RPCError)
            ) {
                return {
                    errorMessage: error.message || _t("Connection lost"),
                    isTransient: true,
                };
            }
            const line = this._pendingDPOPaymentLine();
            this.pos.paymentTerminalInProgress = false;
            if (line) {
                line.setPaymentStatus("force_done");
            }

            if (error instanceof ConnectionLostError) {
                offlineErrorHandler(this.env, error, error);
            } else if (error instanceof RPCError) {
                handleRPCError(error, this.pos.dialog);
            } else {
                throw error;
            }
        }
    }

    _pendingDPOPaymentLine() {
        return this.pos.getPendingPaymentLine("dpopay");
    }

    _getPaymentDate(dateString, timeString) {
        if (!dateString || !timeString) {
            return serializeDateTime(DateTime.now());
        }
        const parsed = DateTime.fromFormat(`${dateString} ${timeString}`, "dd/MM/yyyy HH:mm");
        if (parsed.isValid) {
            return serializeDateTime(parsed);
        }
        const parsedWithSeconds = DateTime.fromFormat(
            `${dateString} ${timeString}`,
            "dd/MM/yyyy HH:mm:ss"
        );
        return serializeDateTime(parsedWithSeconds.isValid ? parsedWithSeconds : DateTime.now());
    }

    _handleError(response, fallbackMessage, status = "retry", targetLine = null) {
        const line = targetLine || this._pendingDPOPaymentLine();
        if (line) {
            line.setPaymentStatus(status);
        }

        this._removePaymentHandler();
        this._showAlert(response?.errorMessage ?? fallbackMessage);
    }

    _showAlert(message, title) {
        this.pos.dialog.add(AlertDialog, {
            title: title || _t("Dpo Pay Error"),
            body: message,
        });
    }

    _stopPendingPayment() {
        return new Promise(
            (resolve) =>
                (this.inactivityTimeout = setTimeout(() => {
                    this.paymentStopped = true;
                    resolve();
                }, CANCEL_REQUEST_TIME_LIMIT_MS))
        );
    }

    _removePaymentHandler() {
        clearTimeout(this.pollingTimeout);
        clearTimeout(this.inactivityTimeout);
        this.paymentStopped = false;
        this.pollingInProgress = false;
        this.cancelAttempt = false;
        this.transientErrorCount = 0;
    }
}

register_payment_method("dpopay", PaymentDPOPay);
