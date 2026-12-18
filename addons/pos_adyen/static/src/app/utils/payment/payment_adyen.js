import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { registry } from "@web/core/registry";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";
import { ConnectionLostError } from "@web/core/network/rpc";
const { DateTime } = luxon;

const POLLING_INTERVAL_MS = 5000;

export class PaymentAdyen extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.paymentLineResolvers = {};
        this.connectWebSocket("ADYEN_LATEST_RESPONSE", ({ payment_method_id }) => {
            if (!this.pos.getPendingPaymentLine("adyen")) {
                return;
            }
            const paymentMethod = this.pos.models["pos.payment.method"].get(payment_method_id);
            paymentMethod?.payment_interface?.handleAdyenStatusResponse();
        });
    }

    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        return this._adyenPay(line.uuid);
    }
    async sendPaymentCancel(line) {
        await super.sendPaymentCancel(...arguments);
        return this._adyenCancel(line);
    }

    setMostRecentServiceId(id) {
        this.most_recent_service_id = id;
    }

    pendingAdyenline() {
        return this.pos.getPendingPaymentLine("adyen");
    }

    sendPaymentAdjust(uuid) {
        const line = this.pos.models["pos.payment"].getBy("uuid", uuid);
        var data = {
            originalReference: line.transaction_id,
            modificationAmount: {
                value: parseInt(line.amount * Math.pow(10, this.pos.currency.decimal_places)),
                currency: this.pos.currency.name,
            },
            merchantAccount: this.payment_method_id.adyen_merchant_account,
            additionalData: {
                industryUsage: "DelayedCharge",
            },
        };

        return this._callAdyen(data, "adjust");
    }

    canBeAdjusted(uuid) {
        const line = this.pos.models["pos.payment"].getBy("uuid", uuid);
        return ["mc", "visa", "amex", "discover"].includes(line.card_type);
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

    _callAdyen(data, operation = false, line) {
        return this.callPaymentMethod("proxy_adyen_request", [
            [this.payment_method_id.id],
            data,
            operation,
        ]).catch((error) => this._handleOdooConnectionFailure(error, line));
    }

    _adyenGetSaleId() {
        var config = this.pos.config;
        return `${config.display_name} (ID: ${config.id})`;
    }

    _adyenCommonMessageHeader() {
        var config = this.pos.config;
        this.most_recent_service_id = Math.floor(Math.random() * Math.pow(2, 64)).toString(); // random ID to identify request/response pairs
        this.most_recent_service_id = this.most_recent_service_id.substring(0, 10); // max length is 10

        return {
            ProtocolVersion: "3.0",
            MessageClass: "Service",
            MessageType: "Request",
            SaleID: this._adyenGetSaleId(config),
            ServiceID: this.most_recent_service_id,
            POIID: this.payment_method_id.adyen_terminal_identifier,
        };
    }

    _adyenPayData(line = this.pendingAdyenline()) {
        const order = line.pos_order_id;
        var config = this.pos.config;
        var data = {
            SaleToPOIRequest: {
                MessageHeader: Object.assign(this._adyenCommonMessageHeader(), {
                    MessageCategory: "Payment",
                }),
                PaymentRequest: {
                    SaleData: {
                        SaleTransactionID: {
                            TransactionID: `${order.uuid}--${order.session_id.id}`,
                            TimeStamp: DateTime.now().toFormat("yyyy-MM-dd'T'HH:mm:ssZZ"), // iso format: '2018-01-10T11:30:15+00:00'
                        },
                    },
                    PaymentTransaction: {
                        AmountsReq: {
                            Currency: this.pos.currency.name,
                            RequestedAmount: line.amount,
                        },
                    },
                },
            },
        };

        data.SaleToPOIRequest.PaymentRequest.SaleData.SaleToAcquirerData =
            config.adyen_ask_customer_for_tip
                ? "tenderOption=AskGratuity&authorisationType=PreAuth"
                : "authorisationType=PreAuth";

        return data;
    }

    _adyenReversalData(line = this.pos.getOrder().getSelectedPaymentline()) {
        const order = line.pos_order_id;
        return {
            SaleToPOIRequest: {
                MessageHeader: Object.assign(this._adyenCommonMessageHeader(), {
                    MessageCategory: "Reversal",
                }),
                ReversalRequest: {
                    ReversalReason: "MerchantCancel",
                    ReversedAmount: Math.abs(line.amount),
                    OriginalPOITransaction: {
                        POITransactionID: {
                            TransactionID: line.uiState.adyenRefundTransactionId,
                            TimeStamp: line.uiState.adyenRefundTransactionTimestamp,
                        },
                    },
                    SaleData: {
                        SaleToAcquirerData: `currency=${this.pos.currency.name}`,
                        SaleTransactionID: {
                            TransactionID: `${order.uuid}--${order.session_id.id}`,
                            TimeStamp: DateTime.utc().toISO(),
                        },
                    },
                },
            },
        };
    }

    _adyenPay(uuid) {
        const line = this.pos.models["pos.payment"].getBy("uuid", uuid);

        if (line.amount < 0 && !line.uiState.adyenRefundTransactionId) {
            this.showPaymentError(_t("Cannot refund non-Adyen transactions via Adyen."), { line });
            return false;
        }

        const data = line.amount < 0 ? this._adyenReversalData(line) : this._adyenPayData(line);
        line.setTerminalServiceId(this.most_recent_service_id);
        return this._callAdyen(data, false, line).then((data) =>
            this._adyenHandleResponse(data, line)
        );
    }

    _adyenCancel(line, ignore_error) {
        var config = this.pos.config;
        var previous_service_id = line?.terminalServiceId ?? this.most_recent_service_id;
        var header = Object.assign(this._adyenCommonMessageHeader(), {
            MessageCategory: "Abort",
        });

        var data = {
            SaleToPOIRequest: {
                MessageHeader: header,
                AbortRequest: {
                    AbortReason: "MerchantAbort",
                    MessageReference: {
                        MessageCategory: "Payment",
                        SaleID: this._adyenGetSaleId(config),
                        ServiceID: previous_service_id,
                    },
                },
            },
        };

        return this._callAdyen(data, false, line).then((data) => {
            // Only valid response is a 200 OK HTTP response which is
            // represented by true.
            if (!ignore_error && data !== true) {
                this.showPaymentError(
                    _t(
                        "Cancelling the payment failed. Please cancel it manually on the payment terminal."
                    ),
                    { line }
                );
            }
            return true;
        });
    }

    _adyenCheckPaymentStatus(paymentServiceId, isRefund, line) {
        const data = {
            SaleToPOIRequest: {
                MessageHeader: Object.assign(this._adyenCommonMessageHeader(), {
                    MessageCategory: "TransactionStatus",
                }),
                TransactionStatusRequest: {
                    ReceiptReprintFlag: true,
                    DocumentQualifier: ["CustomerReceipt", "CashierReceipt"],
                    MessageReference: {
                        SaleID: this._adyenGetSaleId(),
                        ServiceID: paymentServiceId,
                        MessageCategory: isRefund ? "Reversal" : "Payment",
                    },
                },
            },
        };

        return this._callAdyen(data, "payment_status", line);
    }

    /**
     * This method handles the response that comes from Adyen
     * when we first make a request to pay.
     */
    _adyenHandleResponse(response, line) {
        if (!response || (response.error && [401, 403].includes(response.error.status_code))) {
            this.showPaymentError(
                _t("Authentication failed. Please check your Adyen credentials."),
                { line }
            );
            return false;
        }

        response = response.SaleToPOIRequest;
        if (response?.EventNotification?.EventToNotify === "Reject") {
            logPosMessage("PaymentAdyen", "_adyenHandleResponse", `Error from Adyen`, false, [
                response,
            ]);

            var msg = "";
            if (response.EventNotification) {
                var params = new URLSearchParams(response.EventNotification.EventDetails);
                msg = params.get("message");
            }

            this.showPaymentError(_t("An unexpected error occurred. Message from Adyen: %s", msg), {
                line,
            });
            return false;
        } else {
            if (!line) {
                return false;
            }
            line.setPaymentStatus("waitingCard");
            return this.waitForPaymentConfirmation(line);
        }
    }

    _adyenHandlePaymentStatus(response, paymentLine, resolve, pollingIntervalId) {
        const transactionStatus = response.SaleToPOIResponse.TransactionStatusResponse.Response;

        if (transactionStatus.Result === "Success") {
            clearInterval(pollingIntervalId);
            const repeatedResponseMessage =
                response.SaleToPOIResponse.TransactionStatusResponse.RepeatedMessageResponse;
            const body = repeatedResponseMessage.RepeatedResponseMessageBody;
            const header = repeatedResponseMessage.MessageHeader;
            this.processPaymentResponse(paymentLine, header, body);
        } else if (transactionStatus.ErrorCondition === "NotFound") {
            clearInterval(pollingIntervalId);
            resolve(false);
        }
    }

    waitForPaymentConfirmation(paymentLine) {
        return new Promise((resolve) => {
            const serviceId = paymentLine.terminalServiceId;
            this.paymentLineResolvers[paymentLine.uuid] = resolve;

            const intervalId = setInterval(async () => {
                const isPaymentStillValid = () =>
                    this.paymentLineResolvers[paymentLine.uuid] &&
                    paymentLine.terminalServiceId === serviceId &&
                    paymentLine.payment_status === "waitingCard";

                if (!isPaymentStillValid()) {
                    clearInterval(intervalId);
                    return;
                }

                let response;
                try {
                    response = await this._adyenCheckPaymentStatus(
                        serviceId,
                        !!paymentLine.uiState.adyenRefundTransactionId,
                        paymentLine
                    );
                } catch {
                    // Already reported by _handleOdooConnectionFailure
                    clearInterval(intervalId);
                    delete this.paymentLineResolvers[paymentLine.uuid];
                    resolve(false);
                    return;
                }
                if (response && isPaymentStillValid()) {
                    this._adyenHandlePaymentStatus(response, paymentLine, resolve, intervalId);
                }
            }, POLLING_INTERVAL_MS);
        });
    }

    processPaymentResponse(line, header, body) {
        const paymentResponse = body.PaymentResponse ?? body.ReversalResponse;
        const additionalResponse = new URLSearchParams(paymentResponse.Response.AdditionalResponse);
        const isPaymentSuccessful = this.isPaymentSuccessful(
            header,
            paymentResponse.Response,
            line
        );
        if (isPaymentSuccessful) {
            this.handleSuccessResponse(line, paymentResponse, additionalResponse);
        } else {
            this.showPaymentError(_t("Message from Adyen: %s", additionalResponse.get("message")), {
                line,
            });
        }
        // when starting to wait for the payment response we create a promise
        // that will be resolved when the payment response is received.
        // In case this resolver is lost ( for example on a refresh ) we
        // we use the handle_payment_response method on the payment line
        const resolver = this.paymentLineResolvers?.[line.uuid];
        if (resolver) {
            this.paymentLineResolvers[line.uuid] = null;
            resolver(isPaymentSuccessful);
        } else {
            this.handleLostPaymentResponse(line, isPaymentSuccessful);
        }
    }

    /**
     * This method is called from pos_bus when the payment
     * confirmation from Adyen is received via the webhook.
     */
    async handleAdyenStatusResponse() {
        const notification = await this.callPaymentMethod("get_latest_adyen_status", [
            [this.payment_method_id.id],
        ]);

        if (!notification) {
            this._handleOdooConnectionFailure({}, this.pendingAdyenline());
            return;
        }

        const response = notification.SaleToPOIResponse;
        const header = response?.MessageHeader;
        const line = this._adyenFindPaymentLine(
            header,
            response?.PaymentResponse ?? response?.ReversalResponse
        );
        if (!line) {
            logPosMessage(
                "PaymentAdyen",
                "handleAdyenStatusResponse",
                "No pending payment line matches the Adyen response",
                false,
                [notification]
            );
            return;
        }

        this.processPaymentResponse(line, header, response);
    }

    /**
     * Match the webhook response to a payment line through
     * terminal id / order uuid / service id
     */
    _adyenFindPaymentLine(header, paymentResponse) {
        if (header?.POIID !== this.payment_method_id.adyen_terminal_identifier) {
            return;
        }
        const transactionId = paymentResponse?.SaleData?.SaleTransactionID?.TransactionID;
        const orderUuid = transactionId?.split("--")[0];
        const order = orderUuid && this.pos.models["pos.order"].getBy("uuid", orderUuid);
        return order?.payment_ids.find(
            (line) =>
                line.payment_method_id.id === this.payment_method_id.id &&
                line.terminalServiceId === header.ServiceID &&
                !line.isDone() &&
                line.getPaymentStatus() !== "retry"
        );
    }
    isPaymentSuccessful(header, response, line = this.pendingAdyenline()) {
        return header.ServiceID === line?.terminalServiceId && response.Result === "Success";
    }
    handleSuccessResponse(line, payment_response, additional_response) {
        const config = this.pos.config;
        const payment_result = payment_response.PaymentResult;

        const tip_amount = payment_result?.AmountsResp?.TipAmount ?? 0;
        if (config.adyen_ask_customer_for_tip && tip_amount > 0) {
            this.pos.setTipOnOrder(line.pos_order_id, tip_amount);
            line.setAmount(payment_result.AmountsResp.AuthorizedAmount);
        }

        line.transaction_id = payment_response.POIData.POITransactionID.TransactionID;
        line.card_type = additional_response.get("cardType");
        line.cardholder_name = additional_response.get("cardHolderName") || "";
    }

    get paymentErrorTitle() {
        return _t("Adyen Error");
    }
}

registry.category("pos_payment_providers").add("adyen", PaymentAdyen);
