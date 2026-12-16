import { _t } from '@web/core/l10n/translation';
import { rpc, RPCError } from '@web/core/network/rpc';
import { patch } from '@web/core/utils/patch';

import { PaymentForm } from '@payment/interactions/payment_form';

const LOYALTY_PROVIDER_CODES = ['gift_card', 'ewallet'];

patch(PaymentForm.prototype, {

    // #=== DOM MANIPULATION ===#

    /**
     * Debit the gift cards and eWallets in a direct flow.
     *
     * @override method from @payment/interactions/payment_form
     * @private
     * @param {number} providerId - The id of the selected payment option's provider.
     * @param {string} providerCode - The code of the selected payment option's provider.
     * @return {void}
     */
    async _prepareInlineForm(providerId, providerCode) {
        if (!LOYALTY_PROVIDER_CODES.includes(providerCode)) {
            await super._prepareInlineForm(...arguments);
            return;
        }
        this._setPaymentFlow('direct');
    },

    // #=== PAYMENT FLOW ===#

    /**
     * Check that the customer entered a gift card code before the transaction is created.
     *
     * @override method from @payment/interactions/payment_form
     * @private
     * @param {string} providerCode - The code of the selected payment option's provider.
     * @return {void}
     */
    async _initiatePaymentFlow(providerCode) {
        if (providerCode === 'gift_card' && !this._getLoyaltyCardParams().gift_card_code) {
            this._displayErrorDialog(_t("Payment processing failed"), _t("Enter a gift card code."));
            this._enableButton(); // The button has been disabled before initiating the flow
            return;
        }
        await super._initiatePaymentFlow(...arguments);
    },

    /**
     * Debit the gift card or eWallet and redirect the customer to the status page.
     *
     * @override method from @payment/interactions/payment_form
     * @private
     * @param {string} providerCode - The code of the selected payment option's provider.
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @param {string} paymentMethodCode - The code of the selected payment method, if any.
     * @param {object} processingValues - The processing values of the transaction.
     * @return {void}
     */
    async _processDirectFlow(providerCode, paymentOptionId, paymentMethodCode, processingValues) {
        if (!LOYALTY_PROVIDER_CODES.includes(providerCode)) {
            await super._processDirectFlow(...arguments);
            return;
        }
        try {
            await this.waitFor(rpc('/payment/loyalty/pay', {
                reference: processingValues.reference,
                ...this._getLoyaltyCardParams(),
            }));
            window.location = '/payment/status';
        } catch (error) {
            if (!(error instanceof RPCError)) {
                throw error;
            }
            this._displayErrorDialog(_t("Payment processing failed"), error.data.message);
            this._enableButton();
        }
    },

    // #=== GETTERS ===#

    /**
     * Return the card that the customer entered or selected in the inline form.
     *
     * @private
     * @return {object} The `gift_card_code` or `ewallet_id` param of the payment route.
     */
    _getLoyaltyCardParams() {
        const checkedRadio = this.el.querySelector('input[name="o_payment_radio"]:checked');
        const inlineForm = this._getInlineForm(checkedRadio);
        const giftCardInput = inlineForm.querySelector('[name="o_gift_card_code"]');
        if (giftCardInput) {
            return { gift_card_code: giftCardInput.value.trim() };
        }
        // A single eWallet is a hidden input; several eWallets are radio buttons
        const ewalletInput = inlineForm.querySelector(
            'input[name="o_ewallet_id"]:is([type="hidden"], :checked)'
        );
        return { ewallet_id: parseInt(ewalletInput.value) };
    },

});
