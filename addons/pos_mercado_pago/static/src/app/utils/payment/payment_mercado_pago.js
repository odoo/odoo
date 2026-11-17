import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";

export class PaymentMercadoPago extends PaymentInterface {
    async createPaymentIntent() {
        const order = this.pos.getOrder();
        const line = order.getSelectedPaymentline();
        // Build informations for creating a payment intend on Mercado Pago.
        // Data in "external_reference" are send back with the webhook notification
        const infos = {
            amount: parseInt(line.amount * 100, 10),
            additional_info: {
                external_reference: `${this.pos.config.current_session_id.id}_${line.payment_method_id.id}_${order.uuid}`,
                print_on_terminal: true,
            },
        };
        // mp_payment_intent_create will call the Mercado Pago api
        return await this.callPaymentMethod("mp_payment_intent_create", [
            [line.payment_method_id.id],
            infos,
        ]);
    }
    async getLastStatusPaymentIntent() {
        const line = this.pos.getOrder().getSelectedPaymentline();
        // mp_payment_intent_get will call the Mercado Pago api
        return await this.callPaymentMethod("mp_payment_intent_get", [
            [line.payment_method_id.id],
            this.payment_intent.id,
        ]);
    }

    async cancelPaymentIntent() {
        const line = this.pos.getOrder().getSelectedPaymentline();
        // mp_payment_intent_cancel will call the Mercado Pago api
        return await this.callPaymentMethod("mp_payment_intent_cancel", [
            [line.payment_method_id.id],
            this.payment_intent.id,
        ]);
    }

    async getPayment(payment_id) {
        const line = this.pos.getOrder().getSelectedPaymentline();
        // mp_get_payment_status will call the Mercado Pago api
        return await this.callPaymentMethod("mp_get_payment_status", [
            [line.payment_method_id.id],
            payment_id,
        ]);
    }

    setup() {
        super.setup(...arguments);
        this.webhook_resolver = null;
        this.payment_intent = {};

        this.connectWebSocket("MERCADO_PAGO_LATEST_MESSAGE", (payload) => {
            if (payload.config_id === this.pos.config.id) {
                const pendingLine = this.pos.getPendingPaymentLine("mercado_pago");

                if (
                    pendingLine &&
                    pendingLine.payment_method_id.id === payload.payment_method_id &&
                    pendingLine.pos_order_id.uuid === payload.pos_order_uuid
                ) {
                    pendingLine.payment_method_id.payment_terminal.handleMercadoPagoWebhook();
                }
            }
        });
    }

    async sendPaymentRequest(cid) {
        await super.sendPaymentRequest(...arguments);
        const line = this.pos.getOrder().getSelectedPaymentline();
        try {
            // During payment creation, user can't cancel the payment intent
            line.setPaymentStatus("waitingCapture");
            // Call Mercado Pago to create a payment intent
            const payment_intent = await this.createPaymentIntent();
            if (!("id" in payment_intent)) {
                this._showMsg(payment_intent.message, "error");
                return false;
            }
            // Payment intent creation successfull, save it
            this.payment_intent = payment_intent;
            // After payment creation, make the payment intent canceling possible
            line.setPaymentStatus("waitingCard");
            // Wait for payment intent status change and return status result
            return await new Promise((resolve) => {
                this.webhook_resolver = resolve;
            });
        } catch (error) {
            this._showMsg(error, _t("System error"));
            return false;
        }
    }

    async sendPaymentCancel(order, cid) {
        await super.sendPaymentCancel(order, cid);
        if (!("id" in this.payment_intent)) {
            return true;
        }
        const canceling_status = await this.cancelPaymentIntent();
        if ("error" in canceling_status) {
            const message =
                canceling_status.status === 409
                    ? _t("Payment has to be canceled on terminal")
                    : _t("Payment not found (canceled/finished on terminal)");
            this._showMsg(message, "info");
            return canceling_status.status !== 409;
        }
        return true;
    }

    async handleMercadoPagoWebhook() {
        const line = this.pos.getOrder().getSelectedPaymentline();
        const MAX_RETRY = 5; // Maximum number of retries for the "ON_TERMINAL" BUG
        const RETRY_DELAY = 1000; // Delay between retries in milliseconds for the "ON_TERMINAL" BUG

        const showMessageAndResolve = (messageKey, status, resolverValue) => {
            if (!resolverValue) {
                this._showMsg(messageKey, status);
            }
            line.setPaymentStatus("done");
            this.webhook_resolver?.(resolverValue);
            return resolverValue;
        };

        const handleFinishedPayment = async (paymentIntent) => {
            if (paymentIntent.state === "CANCELED") {
                return showMessageAndResolve(_t("Payment has been canceled"), "info", false);
            }
            if (["FINISHED", "PROCESSED"].includes(paymentIntent.state)) {
                const payment = await this.getPayment(paymentIntent.payment.id);
                if (payment.status === "approved") {
                    return showMessageAndResolve(_t("Payment has been processed"), "info", true);
                }
                return showMessageAndResolve(_t("Payment has been rejected"), "info", false);
            }
        };

        // No payment intent id means either that the user reload the page or
        // it is an old webhook -> trash
        if ("id" in this.payment_intent) {
            // Call Mercado Pago to get the payment intent status
            let last_status_payment_intent = await this.getLastStatusPaymentIntent();
            // Bad payment intent id, then it's an old webhook not related with the
            // current payment intent -> trash
            if (this.payment_intent.id == last_status_payment_intent.id) {
                if (
                    ["FINISHED", "PROCESSED", "CANCELED"].includes(last_status_payment_intent.state)
                ) {
                    return await handleFinishedPayment(last_status_payment_intent);
                }
                // BUG Sometimes the Mercado Pago webhook return ON_TERMINAL
                // instead of CANCELED/FINISHED when we requested a payment status
                // that was actually canceled/finished by the user on the terminal.
                // Then the strategy here is to ask Mercado Pago MAX_RETRY times the
                // payment intent status, hoping going out of this status
                if (
                    ["OPEN", "ON_TERMINAL", "PROCESSING"].includes(last_status_payment_intent.state)
                ) {
                    return await new Promise((resolve) => {
                        let retry_cnt = 0;
                        const s = setInterval(async () => {
                            last_status_payment_intent = await this.getLastStatusPaymentIntent();
                            if (
                                ["FINISHED", "PROCESSED", "CANCELED"].includes(
                                    last_status_payment_intent.state
                                )
                            ) {
                                clearInterval(s);
                                resolve(await handleFinishedPayment(last_status_payment_intent));
                            }
                            retry_cnt += 1;
                            if (retry_cnt >= MAX_RETRY) {
                                clearInterval(s);
                                resolve(
                                    showMessageAndResolve(
                                        _t("Payment status could not be confirmed"),
                                        "error",
                                        false
                                    )
                                );
                            }
                        }, RETRY_DELAY);
                    });
                }
                // If the state does not match any of the expected values
                return showMessageAndResolve(_t("Unknown payment status"), "error", false);
            }
        }
    }

    // private methods
    _showMsg(msg, title) {
        this.env.services.dialog.add(AlertDialog, {
            title: _t("Mercado Pago %s", title),
            body: msg,
        });
    }
}

registry.category("electronic_payment_interfaces").add("mercado_pago", PaymentMercadoPago);
