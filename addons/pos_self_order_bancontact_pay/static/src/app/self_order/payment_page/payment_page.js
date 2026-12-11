import { patch } from "@web/core/utils/patch";
import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { _t } from "@web/core/l10n/translation";

patch(PaymentPage.prototype, {
    get showBancontact() {
        return (
            this.selectedPaymentMethod.payment_provider === "bancontact_pay" && this.state.qrCode
        );
    },

    get amount() {
        return this.selfOrder.formatMonetary(this.selfOrder.currentOrder.amount_total, {
            currencyId: this.selfOrder.currency,
        });
    },

    get frameLanguage() {
        const lang = this.selfOrder.currentLanguage?.code?.split("_")?.[0];
        return ["fr", "nl"].includes(lang) ? lang : "fr";
    },

    async processElectronicPayment() {
        try {
            return await super.processElectronicPayment(...arguments);
        } catch (error) {
            if (this.showBancontact && error?.message && !this.state.paymentCancelled) {
                this.selfOrder.notification.add(
                    _t("%s Please try again or select another payment method.", error.message),
                    {
                        type: "danger",
                    }
                );
                this.selfOrder.paymentError = true;
            } else {
                throw error;
            }
        }
    },
});
