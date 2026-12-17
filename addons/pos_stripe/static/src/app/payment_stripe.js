/* global StripeTerminal */

import { markup } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { loadJS } from "@web/core/assets";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

export class PaymentStripe extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.createStripeTerminal();
    }

    stripeUnexpectedDisconnect() {
        // Include a way to attempt to reconnect to a reader ?
        this._showError(_t("Reader disconnected"));
    }

    async stripeFetchConnectionToken() {
        // Do not cache or hardcode the ConnectionToken.
        try {
            const data = await this.callPaymentMethod("stripe_connection_token", []);
            if (data.error) {
                throw data.error;
            }
            return data.secret;
        } catch (error) {
            const { message } = error.data || error;
            this._showError(message, _t("Fetch Token"));
            this.terminal = false;
        }
    }

    async discoverReaders() {
        const discoverResult = await this.terminal.discoverReaders({
            simulated: this.payment_method_id.stripe_serial_number === "SIMULATOR",
        });
        if (discoverResult.error) {
            this._showError(_t("Failed to discover: %s", discoverResult.error));
        } else if (discoverResult.discoveredReaders.length === 0) {
            this._showError(_t("No available Stripe readers."));
        } else {
            // Need to stringify all Readers to avoid to put the array into a proxy Object not interpretable
            // for the Stripe SDK
            this.pos.discoveredReaders = JSON.stringify(discoverResult.discoveredReaders);
        }
    }

    async checkReader() {
        try {
            if (!this.terminal) {
                const createStripeTerminal = await this.createStripeTerminal();
                if (!createStripeTerminal) {
                    throw _t("Failed to load resource: net::ERR_INTERNET_DISCONNECTED.");
                }
            }
        } catch (error) {
            logPosMessage("PaymentStripe", "checkReader", "Error while checking reader", false, [
                error,
            ]);
            this._showError(error);
            return false;
        }
        const line = this.pos.getOrder().getSelectedPaymentline();
        // Because the reader can only connect to one instance of the SDK at a time.
        // We need the disconnect this reader if we want to use another one
        if (
            this.pos.connectedReader != this.payment_method_id.stripe_serial_number &&
            this.terminal.getConnectionStatus() == "connected"
        ) {
            const disconnectResult = await this.terminal.disconnectReader();
            if (disconnectResult.error) {
                this._showError(disconnectResult.error.message, disconnectResult.error.code);
                line.setPaymentStatus("retry");
                return false;
            } else {
                return await this.connectReader();
            }
        } else if (this.terminal.getConnectionStatus() == "not_connected") {
            return await this.connectReader();
        } else {
            return true;
        }
    }

    async connectReader() {
        const line = this.pos.getOrder().getSelectedPaymentline();
        this.pos.discoveredReaders = "[]";
        await this.discoverReaders();
        const discoveredReaders = JSON.parse(this.pos.discoveredReaders);
        for (const selectedReader of discoveredReaders) {
            if (selectedReader.serial_number == this.payment_method_id.stripe_serial_number) {
                try {
                    const connectResult = await this.terminal.connectReader(selectedReader, {
                        fail_if_in_use: true,
                    });
                    if (connectResult.error) {
                        throw connectResult;
                    }
                    this.pos.connectedReader = this.payment_method_id.stripe_serial_number;
                    return true;
                } catch (error) {
                    logPosMessage(
                        "PaymentStripe",
                        "connectReader",
                        "Error when connecting reader",
                        false,
                        [error]
                    );
                    if (error.error) {
                        this._showError(error.error.message, error.code);
                    } else {
                        this._showError(error);
                    }
                    line.setPaymentStatus("retry");
                    return false;
                }
            }
        }
        this._showError(
            _t(
                "Stripe readers %s not listed in your account",
                this.payment_method_id.stripe_serial_number
            )
        );
    }

    _getCapturedCardAndTransactionId(processPayment) {
        const charges = processPayment.paymentIntent.charges;
        if (!charges) {
            return [false, false];
        }

        const intentCharge = charges.data[0];
        const processPaymentDetails = intentCharge.payment_method_details;
        const cardPresentNetwork = processPaymentDetails?.card_present?.network;

        if (processPaymentDetails.type === "interac_present") {
            // Canadian interac payments should not be captured:
            // https://stripe.com/docs/terminal/payments/regional?integration-country=CA#create-a-paymentintent
            return ["interac", intentCharge.id];
        }
        const cardPresentBrand = this.getCardBrandFromPaymentMethodDetails(processPaymentDetails);
        if (cardPresentNetwork === "eftpos_au") {
            // Australian eftpos should not be captured:
            // https://stripe.com/docs/terminal/payments/regional?integration-country=AU
            return [cardPresentBrand, intentCharge.id];
        }

        return [false, false];
    }

    async collectPayment(amount) {
        const line = this.pos.getOrder().getSelectedPaymentline();
        const clientSecret = await this.fetchPaymentIntentClientSecret(
            line.payment_method_id,
            amount
        );
        if (!clientSecret) {
            line.setPaymentStatus("retry");
            return false;
        }
        line.setPaymentStatus("waitingCard");
        const config = this.pos.config;
        const collectPaymentMethod = await this.terminal.collectPaymentMethod(clientSecret, {
            config_override: {
                enable_customer_cancellation: true,
                skip_tipping:
                    config.self_ordering_mode === "kiosk" ||
                    config.set_tip_after_payment ||
                    !(config.iface_tipproduct && config.tip_product_id),
            },
        });
        if (collectPaymentMethod.error) {
            this._showError(collectPaymentMethod.error.message, collectPaymentMethod.error.code);
            line.setPaymentStatus("retry");
            return false;
        } else {
            line.setPaymentStatus("waitingCapture");
            const processPayment = await this.terminal.processPayment(
                collectPaymentMethod.paymentIntent
            );
            line.transaction_id = collectPaymentMethod.paymentIntent.id;
            if (processPayment.error) {
                this._showError(processPayment.error.message, processPayment.error.code);
                line.setPaymentStatus("retry");
                return false;
            } else if (processPayment.paymentIntent) {
                line.setPaymentStatus("waitingCapture");
                const paymentMethodDetails =
                    processPayment.paymentIntent.charges?.data[0]?.payment_method_details;
                line.uiState.stripeCardPresentNetwork = paymentMethodDetails?.card_present?.network;
                line.uiState.stripeOvercaptureSupported =
                    paymentMethodDetails?.card_present?.overcapture_supported;
                await this.addTerminalTip(line, processPayment.paymentIntent);

                const [captured_card_type, captured_transaction_id] =
                    this._getCapturedCardAndTransactionId(processPayment);
                if (captured_card_type && captured_transaction_id) {
                    line.card_type = captured_card_type;
                    line.transaction_id = captured_transaction_id;
                } else {
                    if ((await this.captureAfterPayment(processPayment, line)) === false) {
                        line.setPaymentStatus("retry");
                        return false;
                    }
                }

                line.setPaymentStatus("done");
                return true;
            }
        }
    }

    async addTerminalTip(line, paymentIntent) {
        const tip = paymentIntent.amount_details?.tip?.amount;
        if (tip > 0) {
            const currency = line.pos_order_id.currency;
            const tipProduct = this.pos.config.tip_product_id;
            const existingTip = line.pos_order_id.lines.find(
                (orderLine) => orderLine.product_id.id === tipProduct.id
            );
            await this.pos.setTip(
                (existingTip?.price_unit ?? 0) + currency.round(tip * currency.rounding)
            );
            line.setAmount(paymentIntent.amount * currency.rounding);
        }
    }

    async collectRefund(amount) {
        const line = this.pos.getOrder().getSelectedPaymentline();
        line.setPaymentStatus("waitingCard");

        const paymentId = line.uiState.stripePaymentIdToRefund;
        const refundResult = await this.pos.data.silentCall("pos.payment.method", "stripe_refund", [
            [line.payment_method_id.id],
            paymentId,
            amount,
        ]);

        if (refundResult.error) {
            throw new Error(refundResult.error);
        }
        line.transaction_id = refundResult.id;
        line.setPaymentStatus("done");

        return true;
    }

    async createStripeTerminal() {
        try {
            await loadJS("https://js.stripe.com/terminal/v1/");
            this.terminal = StripeTerminal.create({
                onFetchConnectionToken: this.stripeFetchConnectionToken.bind(this),
                onUnexpectedReaderDisconnect: this.stripeUnexpectedDisconnect.bind(this),
            });
            return true;
        } catch (error) {
            this._showError(_t("Failed to load resource: net::ERR_INTERNET_DISCONNECTED."), error);
            this.terminal = false;
            return false;
        }
    }

    getCardBrandFromPaymentMethodDetails(paymentMethodDetails) {
        // Both `card_present` and `interac_present` are "nullable" so we need to check for their existence, see:
        // https://docs.stripe.com/api/charges/object#charge_object-payment_method_details-card_present
        // https://docs.stripe.com/api/charges/object#charge_object-payment_method_details-interac_present
        // In Canada `card_present` might not be present, but `interac_present` will be
        return (
            paymentMethodDetails?.card_present?.brand ||
            paymentMethodDetails?.interac_present?.brand ||
            ""
        );
    }

    async captureAfterPayment(processPayment, line) {
        // Don't capture if the customer can tip, in that case we
        // will capture later.
        if (!this.canBeAdjusted(line.uuid)) {
            if (
                this.pos.config.set_tip_after_payment &&
                line.uiState.stripeOvercaptureSupported === false
            ) {
                await this.showOvercaptureNotSupportedError();
            }
            const capturePayment = await this.capturePayment(processPayment.paymentIntent.id);
            if (!capturePayment) {
                return false;
            }
            if (capturePayment.charges) {
                line.card_type = this.getCardBrandFromPaymentMethodDetails(
                    capturePayment.charges.data[0].payment_method_details
                );
            }
            line.transaction_id = capturePayment.id;
        }
        return true;
    }

    async showOvercaptureNotSupportedError() {
        const mcc = await this.pos.data.silentCall("pos.payment.method", "stripe_account_mcc", [
            [this.payment_method_id.id],
        ]);
        const mccMessage = mcc
            ? _t("Your current Stripe account's merchant category code (MCC) is %(mcc)s.", { mcc })
            : _t("Your current Stripe account's merchant category code (MCC) is not set.");
        const url =
            "https://docs.stripe.com/terminal/features/collecting-tips/on-receipt#availability";
        const link = markup`<a href="${url}" target="_blank">${_t("Stripe's documentation")}</a>`;
        this._showError(
            _t(
                "Tips can't be added to this Stripe payment. Stripe only allows tips after payment (overcapture) for certain merchant categories and card brands. %(mccMessage)s To check whether your business is eligible, see %(link)s or contact Stripe support.",
                { mccMessage, link }
            )
        );
    }

    async sendPaymentAdjust(uuid) {
        const order = this.pos.getOrder();
        const line = order.getPaymentlineByUuid(uuid);
        const result = await this.capturePayment(line.transaction_id, line.amount, {
            stripe_currency_rounding: line.pos_order_id.currency.rounding,
        });
        return Boolean(result);
    }

    canBeAdjusted(uuid) {
        var order = this.pos.getOrder();
        var line = order.getPaymentlineByUuid(uuid);
        return (
            this.pos.config.set_tip_after_payment &&
            line.payment_method_id.use_payment_terminal === "stripe" &&
            line.card_type !== "interac" &&
            line.uiState.stripeCardPresentNetwork !== "eftpos_au" &&
            line.uiState.stripeOvercaptureSupported !== false
        );
    }

    async capturePayment(paymentIntentId, amount = null, context = {}) {
        try {
            // The kiosk patch of callPaymentMethod drops kwargs, only a tip capture needs them
            const data =
                amount === null
                    ? await this.callPaymentMethod("stripe_capture_payment", [paymentIntentId])
                    : await this.env.services.orm.silent.call(
                          "pos.payment.method",
                          "stripe_capture_payment",
                          [paymentIntentId],
                          { amount, context }
                      );
            if (data.error) {
                throw data.error;
            }
            return data;
        } catch (error) {
            const { message } = error.data || error;
            this._showError(message, _t("Capture Payment"));
            return false;
        }
    }

    async fetchPaymentIntentClientSecret(payment_method, amount) {
        try {
            const data = await this.callPaymentMethod("stripe_payment_intent", [
                [payment_method.id],
                amount,
            ]);
            if (data.error) {
                throw data.error;
            }
            return data.client_secret;
        } catch (error) {
            const { message } = error.data || error;
            this._showError(message, _t("Fetch Secret"));
            return false;
        }
    }

    async sendPaymentRequest(uuid) {
        /**
         * Override
         */
        await super.sendPaymentRequest(...arguments);
        const line = this.pos.getOrder().getSelectedPaymentline();
        const isRefund = line.amount < 0;

        if (isRefund && !line.uiState.stripePaymentIdToRefund) {
            this._showError(_t("You cannot refund a non-Stripe payment via Stripe"));
            return false;
        }

        line.setPaymentStatus("waiting");
        try {
            if (await this.checkReader()) {
                if (isRefund) {
                    return await this.collectRefund(line.amount);
                } else {
                    return await this.collectPayment(line.amount);
                }
            }
        } catch (error) {
            logPosMessage(
                "PaymentStripe",
                "sendPaymentRequest",
                "Error when sending payment request",
                false,
                [error]
            );
            this._showError(String(error));
            return false;
        }
    }

    async sendPaymentCancel(order, uuid) {
        /**
         * Override
         */
        super.sendPaymentCancel(...arguments);
        const line = this.pos.getOrder().getSelectedPaymentline();
        const stripeCancel = await this.stripeCancel();
        if (stripeCancel) {
            line.setPaymentStatus("retry");
            return true;
        }
    }

    async stripeCancel() {
        if (!this.terminal) {
            return true;
        } else if (this.terminal.getConnectionStatus() != "connected") {
            this._showError(_t("Payment cancelled because not reader connected"));
            return true;
        } else {
            const cancelCollectPaymentMethod = await this.terminal.cancelCollectPaymentMethod();
            if (cancelCollectPaymentMethod.error) {
                this._showError(
                    cancelCollectPaymentMethod.error.message,
                    cancelCollectPaymentMethod.error.code
                );
            }
            return true;
        }
    }

    // private methods

    _showError(msg, title) {
        if (!title) {
            title = _t("Stripe Error");
        }
        this.env.services.dialog.add(AlertDialog, {
            title: title,
            body: msg,
        });
    }
}

registry.category("electronic_payment_interfaces").add("stripe", PaymentStripe);
