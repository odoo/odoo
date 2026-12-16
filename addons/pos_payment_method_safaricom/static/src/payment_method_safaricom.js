import { usePlugin } from "@odoo/owl";
import { electronicPaymentRegistry, PaymentMethod } from "@pos_payment_method/payment_method";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { PhoneNumberPopup } from "./components/popups/phone_number_popup";
import { MpesaTransactionPopup } from "./components/popups/mpesa_transaction_popup";

export class PaymentMethodSafaricom extends PaymentMethod {
    supportsRefunds() {
        return false;
    }

    supportsReversals() {
        return false;
    }

    pollingIntervalMs() {
        return 0;
    }

    setup() {
        super.setup(...arguments);
        this.dialog = usePlugin(DialogPlugin);
        this.loading = Promise.withResolvers();
        this._initPaymentMethod();
    }

    async _initPaymentMethod() {
        this.settings = await super._initPaymentMethod(...arguments).catch(this.loading.reject);
        this.loading.resolve();
    }

    async _safaricomMpesaExpressPayment(amount, currencyId, extraArgs, onPaymentComplete) {
        const phoneNumberPromise = Promise.withResolvers();
        this.dialog.add(
            PhoneNumberPopup,
            {
                confirm: phoneNumberPromise.resolve,
                defaultPhoneNumber: extraArgs.phone_number,
            },
            {
                onClose: () => phoneNumberPromise.resolve(null),
            }
        );
        const phoneNumber = await phoneNumberPromise.promise;

        if (!phoneNumber) {
            throw new Error(_t("Phone number is required for M-Pesa payment."));
        }

        return await super.startPayment(
            amount,
            currencyId,
            { ...extraArgs, phone_number: phoneNumber },
            onPaymentComplete
        );
    }

    async _safaricomLipaNaMpesaPayment() {
        const result = await super.startPayment(...arguments);

        const transactionPromise = Promise.withResolvers();
        this.dialog.add(
            MpesaTransactionPopup,
            { qrCode: result.qr_code_img, confirm: transactionPromise.resolve },
            {
                onClose: () => transactionPromise.resolve(null),
            }
        );

        transactionPromise.promise.then(async (transaction) => {
            if (!transaction) {
                this._handlePaymentResponse({
                    transaction_id: result.transaction_id,
                    status: "failed",
                });
                return;
            }
            await this._callPaymentMethod("safaricom_mark_transaction_used", transaction.id);
            this._handlePaymentResponse({
                transaction_id: result.transaction_id,
                status: "paid",
                final_transaction_id: transaction.trans_id,
                final_amount: transaction.amount,
                card_type: "M-Pesa",
                cardholder_name: transaction.phone,
            });
        });

        return result;
    }

    async startPayment(amount) {
        await this.loading.promise;
        if (!Number.isInteger(amount)) {
            throw new Error(
                _t(
                    "Cannot process M-Pesa transactions with decimal amounts. Please use whole units."
                )
            );
        }

        if (this.settings.safaricom_payment_type === "mpesa_express") {
            return await this._safaricomMpesaExpressPayment(...arguments);
        }
        return await this._safaricomLipaNaMpesaPayment(...arguments);
    }

    async cancelTransaction(transactionId) {
        // Safaricom does not support cancellation.
        this._handlePaymentResponse({ transaction_id: transactionId, status: "failed" });
        return {};
    }
}

electronicPaymentRegistry.add("safaricom", PaymentMethodSafaricom);
