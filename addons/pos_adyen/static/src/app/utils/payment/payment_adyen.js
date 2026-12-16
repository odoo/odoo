import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";
const { DateTime } = luxon;

const POLLING_INTERVAL_MS = 3000;

export class PaymentAdyen extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.paymentLineResolvers = {};
    }

    sendPaymentRequest(uuid) {
        super.sendPaymentRequest(uuid);
        return this._adyenPay(uuid);
    }
    sendPaymentCancel(order, uuid) {
        super.sendPaymentCancel(order, uuid);
        return this._adyenCancel();
    }

    setMostRecentServiceId(id) {
        this.most_recent_service_id = id;
    }

    pendingAdyenline() {
        return this.pos.getPendingPaymentLine("adyen");
    }

    _handleOdooConnectionFailure(data = {}) {
        // handle timeout
        var line = this.pendingAdyenline();
        if (line) {
            line.setPaymentStatus("retry");
        }
        this._show_error(
            _t(
                "Could not connect to the Odoo server, please check your internet connection and try again."
            )
        );

        return Promise.reject(data); // prevent subsequent onFullFilled's from being called
    }

    _callAdyen(data, operation = false) {
        return this.pos.data
            .silentCall("pos.payment.method", "proxy_adyen_request", [
                [this.payment_method_id.id],
                data,
                operation,
            ])
            .catch(this._handleOdooConnectionFailure.bind(this));
    }

    _adyenGetSaleId() {
        var config = this.pos.config;
        return `${config.display_name} (ID: ${config.id})`;
    }

    _adyenCommonMessageHeader() {
        var config = this.pos.config;
        const serviceId = Math.floor(Math.random() * Math.pow(2, 64))
            .toString() // random ID to identify request/response pairs
            .substring(0, 10); // max length is 10

        return {
            ProtocolVersion: "3.0",
            MessageClass: "Service",
            MessageType: "Request",
            SaleID: this._adyenGetSaleId(config),
            ServiceID: serviceId,
            POIID: this.payment_method_id.adyen_terminal_identifier,
        };
    }

    _adyenPayData(line = this.pos.getOrder().getSelectedPaymentline()) {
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

        if (config.adyen_ask_customer_for_tip) {
            data.SaleToPOIRequest.PaymentRequest.SaleData.SaleToAcquirerData =
                "tenderOption=AskGratuity";
        }

        return data;
    }

    _adyenPay(uuid) {
        var order = this.pos.getOrder();

        if (order.getSelectedPaymentline().amount < 0) {
            this._show_error(_t("Cannot process transactions with negative amount."));
            return Promise.resolve();
        }

        var line = order.payment_ids.find((paymentLine) => paymentLine.uuid === uuid);
        var data = this._adyenPayData(line);
        // Only payment requests are tracked, so that an abort targets the payment
        this.most_recent_service_id = data.SaleToPOIRequest.MessageHeader.ServiceID;
        line.setTerminalServiceId(this.most_recent_service_id);
        return this._callAdyen(data).then((data) => this._adyenHandleResponse(data, line));
    }

    _adyenCancel(ignore_error) {
        var config = this.pos.config;
        var previous_service_id = this.most_recent_service_id;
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

        return this._callAdyen(data).then((data) => {
            // Only valid response is a 200 OK HTTP response which is
            // represented by true.
            if (!ignore_error && data !== true) {
                this._show_error(
                    _t(
                        "Cancelling the payment failed. Please cancel it manually on the payment terminal."
                    )
                );
            }
            return true;
        });
    }

    _adyenCheckPaymentStatus(paymentServiceId) {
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
                        MessageCategory: "Payment",
                    },
                },
            },
        };

        return this._callAdyen(data, "payment_status");
    }

    _convertReceiptInfo(output_text) {
        return output_text.reduce((acc, entry) => {
            var params = new URLSearchParams(entry.Text);
            if (params.get("name") && !params.get("value")) {
                return acc + "\n" + params.get("name");
            } else if (params.get("name") && params.get("value")) {
                return `${acc}\n${params.get("name")}: ${params.get("value")}`;
            }

            return acc;
        }, "");
    }

    /**
     * This method handles the response that comes from Adyen
     * when we first make a request to pay.
     */
    _adyenHandleResponse(response, line = this.pendingAdyenline()) {
        if (!response || (response.error && response.error.status_code == 401)) {
            this._show_error(_t("Authentication failed. Please check your Adyen credentials."));
            if (line) {
                line.setPaymentStatus("force_done");
            }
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

            this._show_error(_t("An unexpected error occurred. Message from Adyen: %s", msg));
            if (line) {
                line.setPaymentStatus("force_done");
            }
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
        const transactionStatus = response.SaleToPOIResponse?.TransactionStatusResponse?.Response;

        if (transactionStatus?.Result === "Success") {
            clearInterval(pollingIntervalId);
            const repeatedResponseMessage =
                response.SaleToPOIResponse.TransactionStatusResponse.RepeatedMessageResponse;
            const body = repeatedResponseMessage.RepeatedResponseMessageBody;
            const header = repeatedResponseMessage.MessageHeader;
            this.processPaymentResponse(paymentLine, header, body);
        } else if (transactionStatus?.ErrorCondition === "NotFound") {
            clearInterval(pollingIntervalId);
            resolve(false);
        }
    }

    waitForPaymentConfirmation(paymentLine = this.pendingAdyenline()) {
        return new Promise((resolve) => {
            const serviceId = paymentLine.terminalServiceId;
            this.paymentLineResolvers[paymentLine.uuid] = resolve;

            const intervalId = setInterval(async () => {
                const isLineRemoved = () =>
                    !paymentLine.pos_order_id?.payment_ids.some(
                        (line) => line.uuid === paymentLine.uuid
                    );
                const isPaymentStillValid = () =>
                    this.paymentLineResolvers[paymentLine.uuid] &&
                    paymentLine.payment_status === "waitingCard" &&
                    !isLineRemoved();

                if (!isPaymentStillValid()) {
                    clearInterval(intervalId);
                    if (isLineRemoved() || paymentLine.payment_status === "retry") {
                        this.paymentLineResolvers[paymentLine.uuid] = null;
                        resolve(false);
                    }
                    return;
                }

                const response = await this._adyenCheckPaymentStatus(serviceId);
                if (response && isPaymentStillValid()) {
                    this._adyenHandlePaymentStatus(response, paymentLine, resolve, intervalId);
                }
            }, POLLING_INTERVAL_MS);
        });
    }

    processPaymentResponse(line, header, body) {
        const paymentResponse = body.PaymentResponse;
        const additionalResponse = new URLSearchParams(paymentResponse.Response.AdditionalResponse);
        const isPaymentSuccessful = this.isPaymentSuccessful(
            header,
            paymentResponse.Response,
            line
        );
        if (isPaymentSuccessful) {
            this.handleSuccessResponse(line, paymentResponse, additionalResponse);
        } else {
            this._show_error(_t("Message from Adyen: %s", additionalResponse.get("message")));
        }
        // when starting to wait for the payment response we create a promise
        // that will be resolved when the payment response is received.
        // In case this resolver is lost ( for example on a refresh ) we
        // we use the handlePaymentResponse method on the payment line
        const resolver = this.paymentLineResolvers?.[line.uuid];
        if (resolver) {
            this.paymentLineResolvers[line.uuid] = null;
            resolver(isPaymentSuccessful);
        } else {
            line.handlePaymentResponse(isPaymentSuccessful);
        }
    }

    /**
     * This method is called from pos_bus when the payment
     * confirmation from Adyen is received via the webhook.
     */
    async handleAdyenStatusResponse() {
        const notification = await this.pos.data.silentCall(
            "pos.payment.method",
            "get_latest_adyen_status",
            [[this.payment_method_id.id]]
        );

        if (!notification) {
            this._handleOdooConnectionFailure();
            return;
        }

        const response = notification.SaleToPOIResponse;
        const header = response?.MessageHeader;
        const line = this._adyenFindPaymentLine(header, response?.PaymentResponse);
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
     * termina id / order uuid / service id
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

        const cashier_receipt = payment_response.PaymentReceipt.find(
            (receipt) => receipt.DocumentQualifier == "CashierReceipt"
        );

        if (cashier_receipt) {
            line.setCashierReceipt(
                this._convertReceiptInfo(cashier_receipt.OutputContent.OutputText)
            );
        }

        const customer_receipt = payment_response.PaymentReceipt.find(
            (receipt) => receipt.DocumentQualifier == "CustomerReceipt"
        );

        if (customer_receipt) {
            line.setReceiptInfo(
                this._convertReceiptInfo(customer_receipt.OutputContent.OutputText)
            );
        }

        const tip_amount = payment_result.AmountsResp.TipAmount;
        if (config.adyen_ask_customer_for_tip && tip_amount > 0) {
            this.pos.setTipOnOrder(line.pos_order_id, tip_amount);
            line.setAmount(payment_result.AmountsResp.AuthorizedAmount);
        }

        line.transaction_id = additional_response.get("pspReference");
        line.card_type = additional_response.get("cardType");
        line.cardholder_name = additional_response.get("cardHolderName") || "";
    }

    _show_error(msg, title) {
        if (!title) {
            title = _t("Adyen Error");
        }
        this.env.services.dialog.add(AlertDialog, {
            title: title,
            body: msg,
        });
    }
}

register_payment_method("adyen", PaymentAdyen);
