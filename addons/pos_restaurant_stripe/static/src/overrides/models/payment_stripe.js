import { markup } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { PaymentStripe } from "@pos_stripe/app/payment_stripe";
import { patch } from "@web/core/utils/patch";

patch(PaymentStripe.prototype, {
    async captureAfterPayment(processPayment, line) {
        // Don't capture if the customer can tip, in that case we
        // will capture later.
        if (this.canBeAdjusted(line.uuid)) {
            return;
        }
        if (
            this.pos.config.set_tip_after_payment &&
            line.uiState.stripeOvercaptureSupported === false
        ) {
            await this.showOvercaptureNotSupportedError();
        }
        return super.captureAfterPayment(...arguments);
    },

<<<<<<< 110bb5990789d08aab1b16f3f6ef5a01051ab71b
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
    },

    async sendPaymentAdjust(uuid) {
        var order = this.pos.getOrder();
        var line = order.getPaymentlineByUuid(uuid);
        this.capturePaymentStripe(line.transaction_id, line.amount, {
            stripe_currency_rounding: line.currency_id.rounding,
||||||| 426854c3961f4e528e45741761267a2aa2dc8066
    async send_payment_adjust(uuid) {
        const order = this.pos.get_order();
        const line = order.get_paymentline_by_uuid(uuid);
        this.capturePaymentStripe(line.transaction_id, line.amount, {
            stripe_currency_rounding: line.currency_id.rounding,
=======
    async send_payment_adjust(uuid) {
        const order = this.pos.get_order();
        const line = order.get_paymentline_by_uuid(uuid);
        const result = await this.capturePaymentStripe(line.transaction_id, line.amount, {
            stripe_currency_rounding: line.pos_order_id.currency.rounding,
>>>>>>> 31c95b0b9bc69dcedc4aa1c9c41d23bac7fe4f15
        });
        return Boolean(result);
    },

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
    },
});
