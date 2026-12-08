import { usePlugin } from "@odoo/owl";
import { electronicPaymentRegistry, PaymentMethod } from "@pos_payment_method/payment_method";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { formatCurrency } from "@web/core/currency";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { roundDecimals } from "@web/core/utils/numbers";
import { uuid } from "@web/core/utils/strings";

const CENTS_PER_UNIT = 100;

const HTTPS_PORT = 50301;
const HTTP_PORT = 80;
const POST_REQUESTS = {
    login: "/api/user/Login",
    renewToken: "/api/user/RenewToken",
    startPayment: "/api/transaction/StartPayment",
    cancelPayment: "/api/transaction/CancelPayment",
    activeTransaction: "/api/device/ActiveTransaction",
    lastTransaction: "/api/device/LastTransaction",
    startWithdrawal: "/api/transaction/StartWithdrawal",
};

export class PaymentMethodCashmatic extends PaymentMethod {
    supportsRefunds() {
        return true;
    }

    supportsReversals() {
        return false;
    }

    supportsBackendConfirmation() {
        return false;
    }

    pollingIntervalMs() {
        return 400;
    }

    setup() {
        super.setup(...arguments);
        this.dialog = usePlugin(DialogPlugin);
    }

    async _initPaymentMethod() {
        if (!this.cashmaticSettings) {
            this.cashmaticSettings = await super._initPaymentMethod();
        }
    }

    /**
     * @param {string} operation
     * @param {Record<string, string>} [params]
     * @returns {Promise<Record<string, unknown>>}
     */
    async _cashmaticRequest(operation, params = {}, retry = true) {
        const forceHttp = this.cashmaticSettings.cashmatic_use_lna;
        const protocol = forceHttp ? "http:" : window.location.protocol;
        const port = protocol === "http:" ? HTTP_PORT : HTTPS_PORT;
        const url = `${protocol}//${this.cashmaticSettings.cashmatic_ip}:${port}${operation}`;
        let response;
        try {
            response = await fetch(url, {
                method: "POST",
                signal: AbortSignal.timeout(5000),
                headers: {
                    "Content-Type": "application/json",
                    Authorization: `Bearer ${this.token}`,
                },
                body: JSON.stringify(params),
                targetAddressSpace: forceHttp ? "local" : undefined,
            });
        } catch (e) {
            if (e.name === "TimeoutError" || e.name === "AbortError") {
                throw new Error(_t("Cashmatic device unreachable"));
            }
            throw e;
        }

        if (!response.ok) {
            if (retry && (response.status === 401 || response.status === 403)) {
                await this._cashmaticRenewOrLogin();
                return await this._cashmaticRequest(operation, params, false);
            }
            throw new Error(`${response.statusText} - ${response.status}`);
        }

        const cashmaticResult = await response.json();
        if (cashmaticResult.code !== 0) {
            throw new Error(cashmaticResult.message);
        }
        return cashmaticResult.data;
    }

    async _cashmaticRenewOrLogin() {
        try {
            const response = await this._cashmaticRequest(POST_REQUESTS.renewToken, {}, false);
            if (!response?.token) {
                throw new Error("No token");
            }
            this.token = response.token;
        } catch {
            const response = await this._cashmaticRequest(
                POST_REQUESTS.login,
                {
                    username: this.cashmaticSettings.cashmatic_username,
                    password: this.cashmaticSettings.cashmatic_password,
                },
                false
            );
            if (!response?.token) {
                throw new Error("No token");
            }
            this.token = response.token;
        }
    }

    async _startCashmaticTransaction(amount, currencyId, isRefund, onTransactionComplete) {
        await this._initPaymentMethod();
        this.amountInserted.set(0);
        const amountInCents = roundDecimals(amount * CENTS_PER_UNIT, 2);
        const reference = `${uuid()}/${currencyId}`;
        const requestType = isRefund ? POST_REQUESTS.startWithdrawal : POST_REQUESTS.startPayment;
        await this._cashmaticRequest(requestType, {
            amount: amountInCents,
            reference,
        });
        return this._handleTransactionResponse(
            { status: "pending", transaction_id: reference },
            onTransactionComplete
        );
    }

    async startPayment(amount, currencyId, _extraArgs, onPaymentComplete) {
        return this._startCashmaticTransaction(amount, currencyId, false, onPaymentComplete);
    }

    async startRefund(amount, currencyId, _extraArgs, onRefundComplete) {
        return this._startCashmaticTransaction(amount, currencyId, true, onRefundComplete);
    }

    async cancelTransaction() {
        await this._initPaymentMethod();
        await this._cashmaticRequest(POST_REQUESTS.cancelPayment, {});
        return {};
    }

    async getTransactionStatus(transactionId) {
        await this._initPaymentMethod();
        const currencyId = parseInt(transactionId.split("/")[1]);
        const response = await this._cashmaticRequest(POST_REQUESTS.activeTransaction, {});

        if (response.operation !== "idle") {
            const amountInsertedInCents = response.inserted;
            if (amountInsertedInCents > 0) {
                this.amountInserted.set(amountInsertedInCents / CENTS_PER_UNIT);
            }
            return { transaction_id: transactionId, status: "pending" };
        }

        const lastResponse = await this._cashmaticRequest(POST_REQUESTS.lastTransaction, {});

        this.amountInserted.set(null);
        const moneyIn = lastResponse.inserted;
        const moneyOut = lastResponse.dispensed;
        const netAmount = moneyIn - moneyOut;

        if (netAmount === 0) {
            return { transaction_id: transactionId, status: "failed" };
        }

        if (lastResponse.notDispensed > 0) {
            this.showError(
                _t(
                    "The cash machine could not dispense %s. Please give the remaining amount to the customer manually.",
                    formatCurrency(lastResponse.notDispensed / CENTS_PER_UNIT, currencyId)
                )
            );
        }

        return {
            transaction_id: transactionId,
            final_amount: netAmount / CENTS_PER_UNIT,
            status: "paid",
        };
    }

    showError(message) {
        this.dialog.add(AlertDialog, {
            title: _t("Cash Machine Error"),
            body: message,
        });
    }
}

electronicPaymentRegistry.add("cashmatic", PaymentMethodCashmatic);
