/* global ApplePaySession, google, paypal */

import { loadJS } from '@web/core/assets';
import { _t } from '@web/core/l10n/translation';
import { rpc, RPCError } from '@web/core/network/rpc';
import { patch } from '@web/core/utils/patch';

import { PaymentForm } from '@payment/interactions/payment_form';

const PAYPAL_SDK_METHODS = ["venmo", "paypal_paylater", "card", "google_pay", "apple_pay"];
const CARD_INPUT_STYLE = {
    "body": {
        "padding": "0",
        "border-radius": "0.4rem"
    },
    "input": {
        "font-family": '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Ubuntu, "Noto Sans", Arial, sans-serif, "Apple Color Emoji", "Segoe UI Emoji", "Segoe UI Symbol", "Noto Color Emoji"',
        "font-size": "1rem",
        "height": "38px",
        "font-weight": "400",
        "line-height": "1.5",
        "color": "#212529",
        "background": "#FFFFFF",

        "appearance": "none",
        "-webkit-appearance": "none",
        "-moz-appearance": "none",

        "border": "1px solid color-mix(in srgb, currentcolor 15%, transparent)",
        "border-radius": "0.4rem",
        "transition": "background-color 0.05s ease-in-out, border-color 0.05s ease-in-out, box-shadow 0.05s ease-in-out"
    },
    ":focus": {
        "color": "#212529",
        "background": "#FFFFFF",
        "border": "2px solid #b8a5b3",
        "outline": "0",
        "box-shadow": "0 0 0 0.1rem rgba(113, 75, 103, 0.25)"
    },
    ".invalid": {
        "color": "#dc3545"
    }
};

patch(PaymentForm.prototype, {

    setup() {
        super.setup();
        this.paypalData = {}; // Store the component of each instantiated payment method.
        this.selectedOptionId = undefined;
    },

    // #=== DOM MANIPULATION ===#

    /**
     * @override
     */
    async willStart() {
        // Suffix the button IDs to prevent collisions when multiple button containers are present.
        const paypalEnabledButtons = [...document.querySelectorAll('#o_paypal_enabled_button')];
        const paypalDisabledButtons = [...document.querySelectorAll('#o_paypal_disabled_button')];
        paypalEnabledButtons.forEach((button, index) => button.id += `_${index}`);
        paypalDisabledButtons.forEach((button, index) => button.id += `_${index}`);

        await super.willStart(...arguments);
    },

    /**
     * Hides paypal button container if the expanded inline form is another provider.
     * Happens a payment method is switched before the button is rendered on the page by the sdk.
     *
     * @private
     * @param {HTMLInputElement} radio - The radio button linked to the payment option.
     * @return {void}
     */
    async _expandInlineForm(radio) {
        const providerCode = this._getProviderCode(radio);
        if (providerCode !== 'paypal') {
            this._paypalToggleButtonContainers(false);
        }
        await super._expandInlineForm(...arguments);
    },

    /**
     * Prepare the inline form of Paypal for direct payment.
     *
     * The PayPal SDK creates payment buttons based on the client_id and the currency of the order.
     *
     * Two payment buttons are created for each button container: one enabled and one disabled. The
     * enabled button is shown when the user is allowed to click on it, and the disabled button is
     * shown otherwise. This trick is necessary as the PayPal SDK does not provide a way to disable
     * the button after it has been created.
     *
     * The created buttons are saved and reused when switching between different payment methods to
     * avoid recreating the buttons.
     *
     * @override method from @payment/js/payment_form
     * @private
     * @param {number} providerId - The id of the selected payment option's provider.
     * @param {string} providerCode - The code of the selected payment option's provider.
     * @param {number} paymentOptionId - The id of the selected payment option
     * @param {string} paymentMethodCode - The code of the selected payment method, if any.
     * @param {string} flow - The online payment flow of the selected payment option.
     * @return {void}
     */
    async _prepareInlineForm(providerId, providerCode, paymentOptionId, paymentMethodCode, flow) {
        if (providerCode !== 'paypal') {
            await super._prepareInlineForm(...arguments);
            return;
        }

        // If the Paypal SDK doesn't handle the selected payment method, hide the PayPal buttons so
        // the default redirect flow applies instead.
        if (!PAYPAL_SDK_METHODS.includes(paymentMethodCode)) {
            this._paypalToggleButtonContainers(false);
            this.selectedOptionId = paymentOptionId;
            return;
        }

        this._setPaymentFlow('direct');

        // Hide the submit button and let PayPal SDK display the alternative buttons for
        // non-redirect and non-card payment methods.
        const isCard = paymentMethodCode === 'card';
        if (!isCard) {
            this._hideInputs();
            this._paypalToggleLoading(true);
        }

        // Hide the buttons of the previously selected payment option.
        if (this.selectedOptionId && this.selectedOptionId !== paymentOptionId) {
            Object.keys(this.paypalData).forEach(
                id => this._paypalToggleButtonsVisibility(id, false)
            );
        }
        const currentPayPalData = this.paypalData[paymentOptionId];
        if (currentPayPalData && this.selectedOptionId !== paymentOptionId) {
            const paypalSDKURL = this.paypalData[paymentOptionId]['sdkURL'];
            await this.waitFor(this._paypalLoadSDK(paypalSDKURL));
            this._paypalToggleButtonsVisibility(paymentOptionId, true);
        }
        else if (!currentPayPalData) {
            this.paypalData[paymentOptionId] = {};
            const radio = document.querySelector('input[name="o_payment_radio"]:checked');
            this.providerIsLive = this._getProviderIsLive(radio);

            // https://developer.paypal.com/sdk/js/configuration/#link-queryparameters
            const {
                client_id, merchant_id, currency_code, country_code
            } = this._paypalGetInlineFormValues();
            const paypalSDKParams = new URLSearchParams({
                "client-id": client_id,
<<<<<<< d5a6efd7757de0ce6ee2bcf60037b95126b8751f
                "components": "buttons,card-fields,payment-fields,funding-eligibility,googlepay,applepay",
                "buyer-country": country_code,
||||||| 5a7aa9fe9a5bf6ce4c81bd113f71c7b155a5be4f
                "components": "buttons,card-fields,payment-fields,funding-eligibility",
                "buyer-country": country_code,
=======
                "components": "buttons,card-fields,payment-fields,funding-eligibility",
>>>>>>> be71bb5331cfe1b1e7a71879466ad0186babef3e
                "currency": currency_code,
                "enable-funding": "paylater,venmo",
                "intent": "capture",
            });
<<<<<<< d5a6efd7757de0ce6ee2bcf60037b95126b8751f
            if (merchant_id) {
                paypalSDKParams.set("merchant-id", merchant_id);
            }
||||||| 5a7aa9fe9a5bf6ce4c81bd113f71c7b155a5be4f
=======

            if (country_code && !this._getProviderIsLive(radio)) {
                // Only allowed in sandbox
                paypalSDKParams.set("buyer-country", country_code);
            }

>>>>>>> be71bb5331cfe1b1e7a71879466ad0186babef3e
            const paypalSDKURL = `https://www.paypal.com/sdk/js?${paypalSDKParams}`;
            this.paypalData[paymentOptionId]['sdkURL'] = paypalSDKURL;
            await this.waitFor(this._paypalLoadSDK(paypalSDKURL));
            switch (paymentMethodCode) {
                case "card":
                    this._paypalRenderCardFields(paymentOptionId);
                    break;
                case "google_pay":
                    await this.waitFor(this._paypalRenderGooglePayButtons(paymentOptionId));
                    break;
                case "apple_pay":
                    await this.waitFor(this._paypalRenderApplePayButton(paymentOptionId));
                    break;
                default:
                    this._paypalRenderButtons(paymentOptionId, paymentMethodCode);
            }
        }
        // Hide buttons of non selected payment methods
        const checkedRadio = this.el.querySelector('input[name="o_payment_radio"]:checked');
        if (this._getPaymentOptionId(checkedRadio) !== paymentOptionId) {
            this._paypalToggleButtonsVisibility(paymentOptionId, false);
            return;
        }
        if (isCard) {
            this._paypalToggleButtonContainers(false);
        } else {
            this._paypalToggleLoading(false);
        }
        this.selectedOptionId = paymentOptionId;
    },

    /**
     * Load the JS from the PayPal SDK URL and set an identifier dedicated to Odoo, for PayPal to be
     * able to recognize which transactions are originating from Odoo.
     *
     * @private
     * @param {string} paypalSDKURL - The SDK URL that needs to be loaded on the page.
     * @return {void}
     */
    async _paypalLoadSDK(paypalSDKURL) {
        await loadJS(paypalSDKURL);
        const paypalSDKs = document.querySelectorAll(`script[src="${paypalSDKURL}"]`);
        [...paypalSDKs].forEach(sdk => {
            sdk.setAttribute('data-partner-attribution-id', 'ODOO_SP_DIRECT');
        });
    },

    /**
     * Return the PayPal inline form values of the selected payment option.
     *
     * @private
     * @return {object} The inline form values.
     */
    _paypalGetInlineFormValues() {
        const radio = document.querySelector('input[name="o_payment_radio"]:checked');
        return JSON.parse(radio.dataset["paypalInlineFormValues"]);
    },

    /**
     * Show or hide both the PayPal button containers.
     *
     * @private
     * @param {boolean} show - Whether the button containers should be shown.
     * @return {void}
     */
    _paypalToggleButtonContainers(show) {
        for (const container of document.querySelectorAll("#o_paypal_button_container")) {
            container.classList.toggle("d-none", !show);
        }
    },

    /**
     * Show or hide all the buttons rendered for a payment option.
     *
     * @private
     * @param {number} paymentOptionId - The id of the payment option whose buttons to toggle.
     * @param {boolean} show - Whether the buttons should be shown.
     * @return {void}
     */
    _paypalToggleButtonsVisibility(paymentOptionId, show) {
        const paypalData = this.paypalData[paymentOptionId];
        paypalData.enabledButtons?.forEach(btn => show ? btn.show() : btn.hide());
        paypalData.disabledButtons?.forEach(btn => show ? btn.show() : btn.hide());
    },

    /**
     * Show the loading spinner in place of the PayPal button containers, or restore them.
     *
     * @private
     * @param {boolean} isLoading - Whether the spinner should replace the button containers.
     * @return {void}
     */
    _paypalToggleLoading(isLoading) {
        this._paypalToggleButtonContainers(!isLoading);
        for (const paypalLoading of document.querySelectorAll("#o_paypal_loading")) {
            paypalLoading.classList.toggle("d-none", !isLoading);
        }
    },

    /**
     * Render the PayPal card fields in their containers.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    _paypalRenderCardFields(paymentOptionId) {
        if (paypal.CardFields === undefined) {
            this._paypalDisplayNotAvailablePMDialog();
            return;
        }
        const paypalData = this.paypalData[paymentOptionId];
        const cardFieldsOptions = {
            style: CARD_INPUT_STYLE,
            onApprove: this._paypalOnApprove.bind(this),
        };
        if (this.paymentContext["mode"] === "validation") {
            cardFieldsOptions.createVaultSetupToken = () => paypalData.paypalSetupTokenId;
        } else {
            cardFieldsOptions.createOrder = () => paypalData.paypalOrderId;
        }
        const cardFields = paypal.CardFields(cardFieldsOptions);
        paypalData.cardFields = cardFields;
        cardFields
            .NameField({ placeholder: "" })
            .render(document.getElementById("o_paypal_card_name"));
        cardFields
            .NumberField({ placeholder: "" })
            .render(document.getElementById("o_paypal_card_number"));
        cardFields
            .ExpiryField({ placeholder: "" })
            .render(document.getElementById("o_paypal_card_expiry"));
        cardFields
            .CVVField({ placeholder: "" })
            .render(document.getElementById("o_paypal_card_cvv"));
    },

    /**
     * Render the Google Pay buttons provided by the Google Pay SDK in their containers.
     *
     * The buttons are created by Google's SDK, after `isReadyToPay` confirms that the device and
     * browser support Google Pay.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    async _paypalRenderGooglePayButtons(paymentOptionId) {
        if (paypal.Googlepay === undefined) {
            this._paypalDisplayNotAvailablePMDialog();
            return;
        }
        const googlePayConfig = await this.waitFor(paypal.Googlepay().config());
        this.paypalData[paymentOptionId].googlePayConfig = googlePayConfig;
        await this.waitFor(loadJS('https://pay.google.com/gp/p/js/pay.js'));

        const googlePayClient = this._paypalGetGooglePaymentsClient(paymentOptionId);
        const readyToPay = await this.waitFor(googlePayClient.isReadyToPay({
            apiVersion: 2,
            apiVersionMinor: 0,
            allowedPaymentMethods: googlePayConfig.allowedPaymentMethods,
        }));
        if (!readyToPay.result) {
            this._paypalDisplayNotAvailablePMDialog();
            return;
        }
        this._paypalRenderWalletButtons(
            paymentOptionId,
            "google",
            (onClick) => googlePayClient.createButton({
                onClick,
                allowedPaymentMethods: googlePayConfig.allowedPaymentMethods,
                buttonSizeMode: "fill",
            }),
            () => this._paypalOnGooglePayButtonClicked(paymentOptionId),
        );
    },

    /**
     * Render the buttons of a wallet (e.g., Google Pay) in their placeholders.
     *
     * Like the PayPal buttons, an enabled and a disabled button are rendered for each button
     * container, since wallet SDKs do not provide a way to disable a button. The disabled buttons
     * are made inert by the classes of their placeholder.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @param {string} walletName - The name of the wallet (e.g., `google`).
     * @param {function} createButton - Create a wallet button that calls the given `onClick`
     *                                  handler, and return its DOM element.
     * @param {function} onClick - The click handler of the enabled buttons.
     * @return {void}
     */
    _paypalRenderWalletButtons(paymentOptionId, walletName, createButton, onClick) {
        const placeholderSelector = `.o_paypal_${walletName}_pay_button`;
        const paypalData = this.paypalData[paymentOptionId];

        const renderButton = (placeholder, button) => {
            placeholder.replaceChildren(button);
            placeholder.classList.remove("d-none");
            return {
                show: () => placeholder.classList.remove("d-none"),
                hide: () => placeholder.classList.add("d-none"),
            };
        };

        paypalData.enabledButtons = [];
        for (const placeholder of document.querySelectorAll(
            `[id^="o_paypal_enabled_button"] ${placeholderSelector}`
        )) {
            paypalData.enabledButtons.push(renderButton(placeholder, createButton(onClick)));
        }

        paypalData.disabledButtons = [];
        for (const placeholder of document.querySelectorAll(
            `[id^="o_paypal_disabled_button"] ${placeholderSelector}`
        )) {
            paypalData.disabledButtons.push(renderButton(placeholder, createButton(() => {})));
        }
    },

    /**
     * Render the Apple Pay button provided by the Apple Pay SDK in its container.
     *
     * The button is only rendered if the browser supports Apple Pay and PayPal confirms that the
     * merchant is eligible for it.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    async _paypalRenderApplePayButton(paymentOptionId) {
        await this.waitFor(
            loadJS("https://applepay.cdn-apple.com/jsapi/1.latest/apple-pay-sdk.js")
        );
        const applePayConfig = paypal.Applepay
            && window.ApplePaySession?.canMakePayments()
            && await this.waitFor(paypal.Applepay().config());
        if (!applePayConfig?.isEligible) {
            this._paypalDisplayNotAvailablePMDialog();
            return;
        }
        this.paypalData[paymentOptionId].applePayConfig = applePayConfig;
        this._paypalRenderWalletButtons(
            paymentOptionId,
            "apple",
            (onClick) => {
                const button = document.createElement("apple-pay-button");
                button.setAttribute("type", "plain");
                this.addListener(button, "click", onClick);
                return button;
            },
            () => this._paypalOnApplePayButtonClicked(paymentOptionId),
        );
    },

    /**
     * Render the PayPal buttons of the selected payment method if the payment method is eligible
     * for the account.
     *
     * See https://developer.paypal.com/sdk/js/reference.
     * For style options see // https://developer.paypal.com/sdk/js/reference/#link-style
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @param {string} paymentMethodCode - The code of the selected payment method.
     * @return {void}
     */
    _paypalRenderButtons(paymentOptionId, paymentMethodCode) {
        const METHOD_CONFIG = {
            paypal_paylater: {
                fundingSource: paypal.FUNDING.PAYLATER,
                label: "pay",
                color: "gold",
            },
            venmo: {
                fundingSource: paypal.FUNDING.VENMO,
                label: "paypal",
                color: "blue",
            },
        };
        const activeConfig = METHOD_CONFIG[paymentMethodCode];
        const BUTTON_STYLE = {
            layout: "vertical",
            color: activeConfig.color,
            label: activeConfig.label,
            disableMaxWidth: true,
            borderRadius: 6,
        }
        if (!paypal.isFundingEligible(activeConfig.fundingSource)) {
            this._paypalDisplayNotAvailablePMDialog();
            return;
        }
        const paypalData = this.paypalData[paymentOptionId];
        paypalData.enabledButtons = [];
        for (const domButton of document.querySelectorAll('[id^="o_paypal_enabled_button"]')) {
            const enabledButton = paypal.Buttons({
                fundingSource: activeConfig.fundingSource,
                enableVenmoSandbox: !this.providerIsLive,
                style: BUTTON_STYLE,
                createOrder: this._paypalOnClick.bind(this),
                onApprove: this._paypalOnApprove.bind(this),
                onCancel: this._paypalOnCancel.bind(this),
                onError: this._paypalOnError.bind(this),
            });
            enabledButton.render(`#${domButton.id}`);
            paypalData.enabledButtons.push(enabledButton);
        }

        paypalData.disabledButtons = [];
        for (const domButton of document.querySelectorAll('[id^="o_paypal_disabled_button"]')) {
            const disabledButton = paypal.Buttons({
                fundingSource: activeConfig.fundingSource,
                style: {
                    ...BUTTON_STYLE,
                    color: "white",
                },
                // Permanently disable the button
                onInit: (data, actions) => actions.disable(),
            });
            disabledButton.render(`#${domButton.id}`);
            paypalData.disabledButtons.push(disabledButton);
        }
    },

    /**
     * Display an error dialog informing that the selected payment method is not available.
     *
     * @private
     * @return {void}
     */
    _paypalDisplayNotAvailablePMDialog() {
        this._displayErrorDialog(
            _t("Cannot display the payment form"),
            _t("This payment method is not available."),
        );
    },

    // #=== PAYMENT FLOW ===#

    /**
     * Handle the click event of the component and initiate the payment.
     *
     * @private
     * @return {string} - The id of the order created by the payment request
     */
    async _paypalOnClick() {
        await this.waitFor(this.submitForm(new Event("PayPalClickEvent")));
        return this.paypalData[this.selectedOptionId].paypalOrderId;
    },

    _processDirectFlow(providerCode, paymentOptionId, paymentMethodCode, processingValues) {
        if (providerCode !== 'paypal') {
            super._processDirectFlow(...arguments);
            return;
        }
        this.paypalData[paymentOptionId].paypalOrderId = processingValues['order_id'];
        this.paypalData[paymentOptionId].paypalSetupTokenId = processingValues['setup_token_id'];
        this.paypalData[paymentOptionId].paypalTxRef = processingValues['reference'];

        // Submit the card fields to report invalid inputs
        if (paymentMethodCode === 'card') {
            const currentPayPalData = this.paypalData[paymentOptionId];
            if (currentPayPalData && currentPayPalData.cardFields) {
                currentPayPalData.cardFields.submit().catch(error => {
                    this._paypalDisplayErrorDialog(error.message, _t("Validation Error"));
                });
            }
        }
    },

    /**
     * Handle the approval event of the component and complete the payment.
     *
     * @private
     * @return {void}
     */
    async _paypalOnApprove() {
        try {
            await this.waitFor(rpc('/payment/paypal/complete_order', {
                'reference': this.paypalData[this.selectedOptionId].paypalTxRef,
            }));
            // Close the PayPal buttons that were rendered
            const enabledButtons = this.paypalData[this.selectedOptionId]['enabledButtons'];
            if (enabledButtons) {
                for (const enabledButton of enabledButtons) {
                    enabledButton.close();
                }
            }
            window.location = '/payment/status';
        } catch (error) {
            if (error instanceof RPCError) {
                this._paypalDisplayErrorDialog(error.data.message);
            }
            return Promise.reject(error);
        }
    },

    /**
     * Handle the cancel event of the component.
     * @private
     * @return {void}
     */
    _paypalOnCancel() {
        this._enableButton();
    },

    /**
     * Handle the error event of the component.
     * @private
     * @param {object} error - The error in the component.
     * @return {void}
     */
    _paypalOnError(error) {
        const message = error.message;
        this._enableButton();
        // Paypal throws an error if the popup is closed before it can load;
        // this case should be treated as an onCancel event.
        if (message !== "Detected popup close" && !(error instanceof RPCError)) {
            this._displayErrorDialog(_t("Payment processing failed"), message);
        }
    },

    // #=== GOOGLE PAY FLOW ===#

    /**
     * Return the Google Pay `PaymentsClient`, creating it on the first call.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {object} The Google Pay `PaymentsClient`.
     */
    _paypalGetGooglePaymentsClient(paymentOptionId) {
        if (!this.paypalData[paymentOptionId].googlePaymentsClient) {
            this.paypalData[paymentOptionId].googlePaymentsClient =
                new google.payments.api.PaymentsClient({
                    environment: this.providerIsLive ? "PRODUCTION" : "TEST",
                    paymentDataCallbacks: {
                        onPaymentAuthorized: (paymentData) =>
                            this._paypalOnGooglePaymentAuthorized(paymentOptionId, paymentData),
                    },
                });
        }
        return this.paypalData[paymentOptionId].googlePaymentsClient;
    },

    /**
     * Show the Google Pay payment modal when the Google Pay button is clicked.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    async _paypalOnGooglePayButtonClicked(paymentOptionId) {
        const paymentsClient = this._paypalGetGooglePaymentsClient(paymentOptionId);
        const googlePayConfig = this.paypalData[paymentOptionId].googlePayConfig;
        const { currency_code } = this._paypalGetInlineFormValues();
        const paymentDataRequest = {
            apiVersion: 2,
            apiVersionMinor: 0,
            allowedPaymentMethods: googlePayConfig.allowedPaymentMethods,
            merchantInfo: googlePayConfig.merchantInfo,
            transactionInfo: {
                countryCode: googlePayConfig.countryCode,
                currencyCode: currency_code,
                totalPriceStatus: "FINAL",
                totalPrice: String(this.paymentContext["amount"] ?? "0"),
            },
            callbackIntents: ["PAYMENT_AUTHORIZATION"],
        };
        try {
            await this.waitFor(paymentsClient.loadPaymentData(paymentDataRequest));
        } catch (error) {
            if (error instanceof RPCError) {
                this._paypalDisplayErrorDialog(error.data.message);
            }
            return Promise.reject(error);
        }
    },

    /**
     * Create, confirm, and capture the order once the payer authorizes the Google Pay payment.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @param {object} paymentData - The payment data returned by the Google Pay SDK.
     * @return {object} The resulting Google Pay transaction state.
     */
    async _paypalOnGooglePaymentAuthorized(paymentOptionId, paymentData) {
        try {
            await this.waitFor(this.submitForm(new Event("GooglePayAuthorizedEvent")));
            const orderId = false;

            if (!orderId) {
                return this._paypalGetGoogleErrorResponse();
            }

            const confirmOrderParams = {
                orderId: orderId,
                paymentMethodData: paymentData.paymentMethodData,
            };
            const confirmOrderResponse = await this.waitFor(
                paypal.Googlepay().confirmOrder(confirmOrderParams),
            );
            const { status } = confirmOrderResponse;
            switch (status) {
                case "PAYER_ACTION_REQUIRED":
                    this._paypalGoogleHandle3DS(paymentOptionId);
                    return { transactionState: "SUCCESS" };
                case "APPROVED":
                    await this.waitFor(this._paypalGoogleCompleteOrder(paymentOptionId));
                    return { transactionState: "SUCCESS" };
                default:
                    return this._paypalGetGoogleErrorResponse(
                        _t("The payment could not be authorized."),
                    );
            }
        } catch (error) {
            return this._paypalGetGoogleErrorResponse(error.message);
        }
    },

    /**
     * Capture the PayPal order of the Google Pay payment.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {Promise}
     */
    async _paypalGoogleCompleteOrder(paymentOptionId) {
        const paypalData = this.paypalData[paymentOptionId];
        await rpc("/payment/paypal/complete_order", { reference: paypalData.paypalTxRef });
        window.location = "/payment/status";
    },

    /**
     * Initiate the payer action (e.g., 3DS) of the Google Pay payment and capture the order once
     * the payer is authenticated.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    async _paypalGoogleHandle3DS(paymentOptionId) {
        const paypalData = this.paypalData[paymentOptionId];
        this._paypalToggleLoading(true);
        try {
            const { liabilityShift } = await this.waitFor(
                paypal.Googlepay().initiatePayerAction({ orderId: paypalData.paypalOrderId }),
            );
            if (liabilityShift !== "POSSIBLE") {
                this._paypalToggleLoading(false);
                this._paypalDisplayErrorDialog(_t("3D Secure authentication failed."));
                return;
            }
            await this.waitFor(this._paypalGoogleCompleteOrder(paymentOptionId));
        } catch (error) {
            this._paypalToggleLoading(false);
            const message = error instanceof RPCError ? error.data.message : error.message;
            this._paypalDisplayErrorDialog(message);
        }
    },

    /**
     * Return the Google Pay transaction state to report a failed payment authorization.
     *
     * @private
     * @param {string} message - The error message to display on the Google Pay sheet, if any.
     * @return {object} The Google Pay error transaction state.
     */
    _paypalGetGoogleErrorResponse(message) {
        this._enableButton();
        const errorResponse = { transactionState: "ERROR" };
        if (message) {
            errorResponse.error = { intent: "PAYMENT_AUTHORIZATION", message };
        }
        return errorResponse;
    },

    // #=== APPLE PAY FLOW ===#

    /**
     * Open the Apple Pay payment sheet when the Apple Pay button is clicked.
     *
     * The `ApplePaySession` must be created synchronously within the click handler, as Apple only
     * allows opening the payment sheet in response to a user gesture.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @return {void}
     */
    _paypalOnApplePayButtonClicked(paymentOptionId) {
        const applePayConfig = this.paypalData[paymentOptionId].applePayConfig;
        const { currency_code, merchant_name } = this._paypalGetInlineFormValues();
        const paymentRequest = {
            countryCode: applePayConfig.countryCode,
            currencyCode: currency_code,
            merchantCapabilities: applePayConfig.merchantCapabilities,
            supportedNetworks: applePayConfig.supportedNetworks,
            requiredBillingContactFields: ["name", "phone", "email", "postalAddress"],
            total: {
                label: merchant_name,
                amount: String(this.paymentContext["amount"]),
                type: "final",
            },
        };
        const session = new ApplePaySession(4, paymentRequest);
        session.onvalidatemerchant = (event) =>
            this._paypalOnApplePayValidateMerchant(session, event);
        session.onpaymentauthorized = (event) =>
            this._paypalOnApplePayPaymentAuthorized(paymentOptionId, session, event);
        session.oncancel = this._paypalOnCancel.bind(this);
        session.begin();
    },

    /**
     * Validate the merchant with PayPal when Apple requests it before showing the payment sheet.
     *
     * @private
     * @param {ApplePaySession} session - The current Apple Pay session.
     * @param {Event} event - The `validatemerchant` event of the session.
     * @return {void}
     */
    async _paypalOnApplePayValidateMerchant(session, event) {
        try {
            const { merchantSession } = await this.waitFor(
                paypal.Applepay().validateMerchant({ validationUrl: event.validationURL }),
            );
            session.completeMerchantValidation(merchantSession);
        } catch (error) {
            session.abort();
            this._paypalDisplayErrorDialog(error.message);
        }
    },

    /**
     * Create, confirm, and capture the order once the payer authorizes the Apple Pay payment.
     *
     * @private
     * @param {number} paymentOptionId - The id of the selected payment option.
     * @param {ApplePaySession} session - The current Apple Pay session.
     * @param {Event} event - The `paymentauthorized` event of the session.
     * @return {void}
     */
    async _paypalOnApplePayPaymentAuthorized(paymentOptionId, session, event) {
        const paypalData = this.paypalData[paymentOptionId];
        // Reset order id in case it was set from previous attempt
        paypalData.paypalOrderId = undefined;
        try {
            await this.waitFor(this.submitForm(new Event("ApplePayAuthorizedEvent")));
            const orderId = paypalData.paypalOrderId;
            if (!orderId) {
                session.completePayment(ApplePaySession.STATUS_FAILURE);
                return;
            }
            await this.waitFor(
                paypal.Applepay().confirmOrder({
                    orderId: orderId,
                    token: event.payment.token,
                    billingContact: event.payment.billingContact,
                }),
            );
            await this.waitFor(
                rpc("/payment/paypal/complete_order", { reference: paypalData.paypalTxRef }),
            );
            session.completePayment(ApplePaySession.STATUS_SUCCESS);
            window.location = "/payment/status";
        } catch (error) {
            session.completePayment(ApplePaySession.STATUS_FAILURE);
            const message = error instanceof RPCError ? error.data.message : error.message;
            this._paypalDisplayErrorDialog(message);
        }
    },

    /**
     * Display an error dialog and re-enable the payment button.
     *
     * @private
     * @param {string} message - The error message.
     * @param {string} title - The title of the dialog.
     * @return {void}
     */
    _paypalDisplayErrorDialog(message, title = _t("Payment processing failed")) {
        this._displayErrorDialog(title, message);
        this._enableButton();  // The button has been disabled before initiating the flow.
    }
});
