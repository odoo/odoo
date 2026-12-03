import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { roundPrecision } from "@web/core/utils/numbers";
import { _t } from "@web/core/l10n/translation";
import { uuidv4 } from "@point_of_sale/utils";
import { getPaymentMismatchErrorMessage } from "../utils/error_messages";

/**
 * How the Viva.com app is opened and where it sends its result back.
 */
export const vivaAppRequest = {
    isAvailable() {
        return navigator.userAgent.toLowerCase().includes("android");
    },

    async callback(path) {
        return `${window.location.origin}${path}`;
    },

    async params(params) {
        return params;
    },

    async open(url) {
        window.open(url, "_self");
    },
};

/**
 * This hook is used to handle the Viva Wallet app integration in the POS.
 * API documentation: https://developer.viva.com/apis-for-point-of-sale/card-terminal-apps/android-app/sale/
 */
export const useVivaApp = (validateCallback) => {
    const pos = usePos();
    const dialog = useService("dialog");
    const order = pos.getOrder();

    /**
     * This function determines if the payment method is a Viva Wallet and
     * if the device should use the Viva Wallet app to process the payment.
     *
     * @param {Object} pm - The payment method object.
     */
    const use = (pm) => vivaAppRequest.isAvailable() && pm.payment_provider === "viva_com";

    /**
     * Since we have a new router, the vivawallet callback URL will directly
     * target the receipt screen, so we need to check if the URL contains
     * the result of the payment and if it does, we need to process it
     * and update the payment line accordingly.
     */
    const process = async () => {
        const urlParams = new URLSearchParams(window.location.search);
        const status = urlParams.get("status");
        const action = urlParams.get("action");
        const ref = urlParams.get("referenceNumber");
        const bankId = urlParams.get("bankId");

        if (urlParams.get("viva_com_error") === "mismatch") {
            const msg = getPaymentMismatchErrorMessage(Object.fromEntries(urlParams));
            dialog.add(AlertDialog, {
                title: _t("Viva.com Payment Error"),
                body: msg,
            });
            const newUrl = window.location.href.split("?")[0];
            window.history.replaceState({}, document.title, newUrl);
            return;
        }

        if (!action || !status) {
            return;
        }

        const order = pos.getOrder();
        await pos.syncAllOrders({ orders: [order] });
        const line = pos
            .getOrder()
            .payment_ids.find((l) => l.payment_method_id.payment_provider === "viva_com");

        if (status === "success") {
            line.payment_status = "done";
            line.transaction_id = ref;
            line.card_type = bankId;
            await validateCallback({ isForceValidate: true });
        } else {
            // Used identifier is clientTransactionId which is sent during payment initiation
            // If status is not success, the error message will be returned via message field
            const message = urlParams.get("message");
            line?.delete();
            dialog.add(AlertDialog, {
                title: _t("Viva Wallet Payment Error"),
                body: _t(
                    "Please note that your order has not been finalized, try again or choose another payment method. (%s)",
                    message
                ),
            });
        }

        // Remove the URL parameters to avoid processing them again
        const newUrl = window.location.href.split("?")[0];
        window.history.replaceState({}, document.title, newUrl);
    };

    /**
     * This function is used to abort a payment already sent to the
     * Viva Wallet app through the android intention system
     *
     * @param {Object} line
     */
    const abort = async (line) => {
        const callbackLink = await vivaAppRequest.callback(
            `/pos_viva_com/${pos.config.id}/abort/${line.pos_order_id.uuid}`
        );
        const url =
            "vivapayclient://pay/v1" +
            "?appId=com.odoo.mobile" +
            "&action=abort" +
            `&callback=${callbackLink}`;
        await vivaAppRequest.open(url);
    };

    /**
     * This function is used to open the Viva Wallet app
     * and start the payment process. It will open the app with the
     * necessary parameters to process the payment.
     *
     * @param {Object} paymentMethod
     * @param {Boolean} isRefund
     */
    const start = async (paymentMethod, isRefund = false) => {
        const addResult = order.addPaymentline(paymentMethod);
        if (!addResult.status) {
            dialog.add(AlertDialog, { title: _t("Oh snap !"), body: addResult.data });
            return;
        }
        const line = addResult.data;
        try {
            line.viva_com_session_id = `${order.uuid}-${uuidv4()}`;
            await pos.syncAllOrders({ orders: [order], throw: true });
            await pos.data.synchronizeLocalDataInIndexedDB();

            const params = {
                appId: "com.odoo.mobile",
                amount: roundPrecision(Math.abs(line.amount * 100)),
                show_receipt: true,
                show_transaction_result: true,
                show_rating: true,
                callback: await vivaAppRequest.callback(
                    `/pos_viva_com/${pos.config.id}/payment/${order.uuid}`
                ),
            };
            params.action = isRefund ? "unreferenced_refund" : "sale";
            params.clientTransactionId = line.viva_com_session_id;
            if (!isRefund) {
                params.ISV_currencyCode = pos.currency.iso_numeric.toString();
                params.ISV_merchantId = `${line.viva_com_session_id}/${pos.session.id}`;
                params.tipAmount = 0;
                params.paymentMethod = "CardPresent";

                if (order.partner) {
                    params.ISV_customerTrns = `${order.partner.name}-${order.partner.email}`;
                }
            }
            const query = Object.entries(await vivaAppRequest.params(params, { pos, order, line }))
                .map(([key, value]) => `${key}=${value}`)
                .join("&");

            line.setPaymentStatus("waitingCard");
            await vivaAppRequest.open(`vivapayclient://pay/v1?${query}`);
        } catch {
            line.delete();
            dialog.add(AlertDialog, {
                title: _t("Viva Wallet Payment Error"),
                body: _t(
                    "Please note that your order has not been finalized, try again or choose another payment method."
                ),
            });
        }
    };

    const isIntegrated = (line) => {
        if (!line) {
            return false;
        }
        const usingApp = window.localStorage.getItem("vivawallet_app_answer") === "true";
        const isVivaMethod = line.payment_method_id.payment_provider === "viva_com";

        return vivaAppRequest.isAvailable() && usingApp && isVivaMethod;
    };

    const resetIntegration = (line) => {
        window.localStorage.removeItem("vivawallet_app_answer");
        abort(line);
    };

    const hasRefused = () => window.localStorage.getItem("vivawallet_app_answer") === "false";

    const forgetIntegration = () => {
        window.localStorage.removeItem("vivawallet_app_answer");
    };

    return {
        use,
        process,
        start,
        abort,
        isIntegrated,
        resetIntegration,
        hasRefused,
        forgetIntegration,
    };
};
