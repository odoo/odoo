import { electronicPaymentRegistry, PaymentMethod } from "@pos_payment_method/payment_method";
import { _t } from "@web/core/l10n/translation";

export class PaymentMethodQfPay extends PaymentMethod {
    supportsRefunds() {
        return false;
    }

    supportsReversals() {
        return true;
    }

    pollingIntervalMs() {
        return 0;
    }

    setup() {
        super.setup(...arguments);
        this.loading = Promise.withResolvers();
        this._initPaymentMethod();
    }

    async _initPaymentMethod() {
        this.terminalIp = await super._initPaymentMethod().catch(this.loading.reject);
        this.loading.resolve();
    }

    /**
     * @param {string} endpoint
     * @param {string} signedPayload
     */
    async _callQfPay(endpoint, signedPayload) {
        try {
            await this.loading.promise;
            const result = await fetch(`https://${this.terminalIp}:9001/api/pos/${endpoint}`, {
                method: "POST",
                headers: {
                    Accept: "application/json",
                    "Content-Type": "application/json",
                },
                body: JSON.stringify(signedPayload),
            });
            const response = await result.json();

            if (response.respcd !== "6000") {
                // Don't show error message when a request is canceled from the terminal
                if (response.respcd !== "6001") {
                    throw new Error(
                        `Error Code: ${response.respcd}\nError Message: ${
                            response.resperr || response.respmsg || _t("Unknown error occurred")
                        }`
                    );
                }
            }
            return response.data ? JSON.parse(response.data) : true;
        } catch (error) {
            if (error.name == "TypeError" && error.message == "Failed to fetch") {
                throw new Error(
                    _t(
                        "Failed to connect to the QFPay terminal. This might be a certificate issue.\nMake sure you imported the certificates provided by QFPay on this machine."
                    )
                );
            }
            throw error;
        }
    }

    async startPayment() {
        const result = await super.startPayment(...arguments);
        await this._callQfPay("trade", result.qfpay_payload);
        return result;
    }

    async startReversal() {
        const result = await super.startReversal(...arguments);
        await this._callQfPay("cancel", result.qfpay_payload);
        return result;
    }

    async cancelTransaction() {
        const result = await super.cancelTransaction(...arguments);
        await this._callQfPay("cancel_request", result.qfpay_payload);
        return result;
    }
}

electronicPaymentRegistry.add("qfpay", PaymentMethodQfPay);
