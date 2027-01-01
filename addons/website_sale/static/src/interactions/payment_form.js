import { useListener } from '@odoo/owl';
import { location } from '@web/core/browser/browser';
import { patch } from '@web/core/utils/patch';
import { url, redirect } from "@web/core/utils/urls";

import { PaymentForm } from '@payment/interactions/payment_form';

patch(PaymentForm.prototype, {

    /**
     * @override
     */
    setup() {
        super.setup();
        const submitButtons = document.querySelectorAll('button[name="o_payment_submit_button"]');
        const boundSubmitForm = this.submitForm.bind(this);
        // Create an event listener for the payment submit buttons located outside the payment form.
        // The payment form already handles those that are located inside it.
        submitButtons.forEach(submitButton => {
            if (!this.el.contains(submitButton)) { // The button is outside the payment form.
                submitButton.addEventListener('click', boundSubmitForm);
                this.registerCleanup(
                    () => submitButton.removeEventListener('click', boundSubmitForm)
                );
            }
        });
        // The form rendered by the shop, e.g. its list of providers, depends on the cart amount
        if (this.paymentContext.transactionRoute?.startsWith('/shop/payment/transaction/')) {
            useListener(this.services.cart.bus, 'cart_amount_changed', () => location.reload());
        }
    },

    start() {
        // Display the payment status message if present in the URL
        const params = new URLSearchParams(window.location.search);
        const paymentMsg = params.get("payment_msg");
        if (paymentMsg) {
            const paymentMsgType = params.get("payment_msg_type") || "danger";
            // Clean the URL from the payment status message
            params.delete("payment_msg");
            params.delete("payment_msg_type");
            history.replaceState( // Avoid redirecting
                null, "", url(window.location.pathname, Object.fromEntries(params))
            );
            this.services.notification.add(paymentMsg, { type: paymentMsgType, sticky: true });
        }
    },

    /**
     * Redirect the user if the checkout progress wasn't complete at the transaction creation.
     * @override
     */
    _handlePaymentProcessingError(processingValues) {
        if (processingValues.redirect) {
            redirect(processingValues.redirect);
        } else {
            super._handlePaymentProcessingError(processingValues);
        }
    },
});
