import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { roundPrecision } from "@web/core/utils/numbers";
import { uuidv4 } from "@point_of_sale/utils";
import { registry } from "@web/core/registry";
import { ConnectionLostError } from "@web/core/network/rpc";
import { getPaymentMismatchErrorMessage } from "./utils/error_messages";

// Due to consistency issues with the webhook, we also poll
// the status of the payment periodically as a fallback.
const POLLING_INTERVAL_MS = 5000;

export class PaymentVivaCom extends PaymentInterface {
    /*
     Developer documentation:
    https://developer.viva.com/apis-for-point-of-sale/card-terminals-devices/rest-api/eft-pos-api-documentation/
    */

    setup() {
        super.setup(...arguments);
        this.connectWebSocket("VIVA_COM_LATEST_RESPONSE", (payload) => {
            if (payload.config_id === this.pos.config.id) {
                const paymentLine = this.pos.models["pos.payment"].find(
                    (line) => line.viva_com_session_id === payload.session_id
                );

                if (
                    paymentLine &&
                    !paymentLine.isDone() &&
                    paymentLine.getPaymentStatus() !== "retry"
                ) {
                    paymentLine.payment_method_id.payment_interface.handleVivaComStatusResponse(
                        paymentLine,
                        payload
                    );
                }
            }
        });
        this.paymentLineResolvers = {};
    }
    async sendPaymentRequest(line) {
        super.sendPaymentRequest(...arguments);
        return await this._viva_com_pay(line);
    }
    async sendPaymentCancel(line) {
        super.sendPaymentCancel(...arguments);
        return await this._viva_com_cancel(line);
    }

    getCashRegisterId() {
        return this.pos.accessRight?.loggedCashier?.name?.trim() || this.pos.config.name;
    }

    _call_viva_com(data, action, paymentLine) {
        return this.callPaymentMethod(action, [[this.payment_method_id.id], data]).catch(
            this._handleOdooConnectionFailure.bind(this, paymentLine)
        );
    }

    _handleOdooConnectionFailure(paymentLine, data = {}) {
        const connectionLost = data instanceof ConnectionLostError;
        if (!paymentLine.isDone()) {
            paymentLine.setPaymentStatus(connectionLost ? "force_done" : "retry");
        }
        const connectionMessage = _t(
            "Could not connect to the Odoo server, please check your internet connection and try again."
        );
        this.showPaymentError(
            connectionLost
                ? connectionMessage
                : data.data?.message || data.message || connectionMessage,
            { line: paymentLine }
        );

        return Promise.reject(data); // prevent subsequent onFullFilled's from being called
    }

    _viva_com_handle_response(response, paymentLine) {
        if (response.error) {
            this.showPaymentError(response.error, { line: paymentLine });
            return false;
        }
        paymentLine.setPaymentStatus("waitingCard");
        return this.waitForPaymentConfirmation(paymentLine);
    }

    async _viva_com_pay(line) {
        const order = line.pos_order_id;
        let customerTrns = " ";

        if (order.partner) {
            customerTrns = order.partner.name + " - " + order.partner.email;
        }

        line.viva_com_session_id = order.uuid + " - " + uuidv4();
        const cashRegisterId = this.getCashRegisterId();
        var data = {
            sessionId: line.viva_com_session_id,
            parentSessionId: line.uiState.vivaComParentSessionId,
            terminalId: line.payment_method_id.viva_com_terminal_id,
            cashRegisterId,
            amount: roundPrecision(Math.abs(line.amount * 100)),
            currencyCode: this.pos.currency.iso_numeric.toString(),
            merchantReference: line.viva_com_session_id + "/" + this.pos.session.id,
            customerTrns: customerTrns,
            preauth: false,
            maxInstalments: 0,
            tipAmount: 0,
        };

        try {
            await this.pos.syncAllOrders?.({ orders: [order], throw: true });
        } catch {
            this.showPaymentError(
                _t(
                    "Could not sync the order before starting the Viva.com payment. Please try again."
                ),
                { line }
            );
            return false;
        }

        const action =
            line.amount < 0 ? "viva_com_send_refund_request" : "viva_com_send_payment_request";

        return this._call_viva_com(data, action, line).then((data) =>
            this._viva_com_handle_response(data, line)
        );
    }

    async _viva_com_cancel(line) {
        const cashRegisterId = this.getCashRegisterId();
        var data = {
            sessionId: line.viva_com_session_id,
            cashRegisterId,
        };
        return this._call_viva_com(data, "viva_com_send_payment_cancel", line).then((data) => {
            if (data.error) {
                this.showPaymentError(data.error, { line });
            }
            return true;
        });
    }

    /**
     * This method is called from pos_bus when the payment
     * confirmation from Viva.com is received via the webhook and confirmed in the retrieve_session_id.
     */
    handleVivaComStatusResponse(paymentLine, notification) {
        if (!notification) {
            this._handleOdooConnectionFailure(paymentLine);
            return;
        }

        const isPaymentSuccessful = this.isPaymentSuccessful(notification);
        if (isPaymentSuccessful) {
            this.handleSuccessResponse(paymentLine, notification);
        } else if (notification.mismatch) {
            const err = getPaymentMismatchErrorMessage(notification.mismatch);
            this.showPaymentError(err, { title: _t("Viva.com Payment Error"), line: paymentLine });
        } else {
            this.showPaymentError(_t("Message from Viva.com: %s", notification.error), {
                line: paymentLine,
            });
        }

        // when starting to wait for the payment response we create a promise
        // that will be resolved when the payment response is received.
        // In case this resolver is lost ( for example on a refresh )
        // we use the handlePaymentResponse method on the payment line
        const resolver = this.paymentLineResolvers?.[paymentLine.uuid];
        if (resolver) {
            this.paymentLineResolvers[paymentLine.uuid] = null;
            resolver(isPaymentSuccessful);
        } else {
            this.handleLostPaymentResponse(paymentLine, isPaymentSuccessful);
        }
    }

    isPaymentSuccessful(notification) {
        return notification && notification.success;
    }

    waitForPaymentConfirmation(paymentLine) {
        return new Promise((resolve) => {
            const sessionId = paymentLine.viva_com_session_id;
            this.paymentLineResolvers[paymentLine.uuid] = resolve;
            let connectionLost = false;
            const intervalId = setInterval(async () => {
                const isPaymentStillValid = () =>
                    this.paymentLineResolvers[paymentLine.uuid] &&
                    sessionId === paymentLine.viva_com_session_id;
                if (!isPaymentStillValid()) {
                    clearInterval(intervalId);
                    return;
                }

                let result;
                try {
                    result = await this.callPaymentMethod("viva_com_get_payment_status", [
                        [this.payment_method_id.id],
                        sessionId,
                    ]);
                } catch {
                    // Connection failure during polling — the payment may have
                    // gone through on Viva's side. Keep polling silently until
                    // we get a definitive answer.
                    if (!connectionLost) {
                        connectionLost = true;
                        this.notification.add(
                            _t(
                                "No internet connection. Waiting for recovery to confirm the payment..."
                            ),
                            { type: "warning" }
                        );
                    }
                    return;
                }
                connectionLost = false;
                if ("success" in result && isPaymentStillValid()) {
                    clearInterval(intervalId);
                    if (this.isPaymentSuccessful(result)) {
                        this.handleSuccessResponse(paymentLine, result);
                        resolve(true);
                    } else if (result.mismatch) {
                        const err = getPaymentMismatchErrorMessage(result.mismatch);
                        this.showPaymentError(err, {
                            title: _t("Viva.com Payment Error"),
                            line: paymentLine,
                        });
                        resolve(false);
                    } else {
                        this.showPaymentError(_t("Message from Viva.com: %s", result.message), {
                            line: paymentLine,
                        });
                        resolve(false);
                    }
                    this.paymentLineResolvers[paymentLine.uuid] = null;
                }
            }, POLLING_INTERVAL_MS);
        });
    }

    handleSuccessResponse(line, notification) {
        line.transaction_id = notification.transactionId;
        line.card_type = notification.cardType;
        line.card_brand = notification.applicationLabel;
        line.card_no = notification.primaryAccountNumberMasked;
    }

    get paymentErrorTitle() {
        return _t("Viva.com Error");
    }
}

registry.category("pos_payment_providers").add("viva_com", PaymentVivaCom);
