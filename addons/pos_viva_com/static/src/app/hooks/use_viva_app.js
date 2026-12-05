import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { roundPrecision } from "@web/core/utils/numbers";
import { _t } from "@web/core/l10n/translation";
import { uuidv4 } from "@point_of_sale/utils";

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
    const use = (pm) => {
        const isAndroid = navigator.userAgent.toLowerCase().includes("android");
        return isAndroid && pm.payment_provider === "viva_com";
    };

    /**
     * This function is used to abort a payment already sent to the
     * Viva Wallet app through the android intention system
     *
     * @param {Object} line
     */
    const abort = async (line) => {
        const baseUrl = window.location.origin;
        const callbackPath = `/pos_viva_com/${pos.config.id}/abort/${line.pos_order_id.uuid}`;
        const callbackLink = `${baseUrl}${callbackPath}`;
        const url =
            "vivapayclient://pay/v1" +
            "?appId=com.odoo.mobile" +
            "&action=abort" +
            `&callback=${callbackLink}`;
        window.open(url, "_self");
    };

    /**
     * This function is used to open the Viva Wallet app
     * and start the payment process. It will open the app with the
     * necessary parameters to process the payment.
     *
     * @param {Object} paymentMethod
     * @param {Boolean} isRefund
     */
    const start = async (line, isRefund = false) => {
        try {
            line.transaction_id = `${line.uuid}-${uuidv4()}`;
            line.setPaymentStatus("waitingCard");
            await pos.syncAllOrders({ orders: [order], throw: true });
            await pos.data.synchronizeLocalDataInIndexedDB();

            const baseUrl = window.location.origin;
            const callbackPath = `/pos_viva_com/${pos.config.id}/order/${order.uuid}/payment/${line.uuid}`;
            const callbackLink = `${baseUrl}${callbackPath}`;

            let url =
                "vivapayclient://pay/v1" +
                "?appId=com.odoo.mobile" +
                `&amount=${roundPrecision(Math.abs(line.amount * 100))}` +
                "&show_receipt=true" +
                "&show_transaction_result=true" +
                "&show_rating=true" +
                `&callback=${callbackLink}`;

            if (isRefund) {
                url += `&action=unreferenced_refund`;
            } else {
                url += `&action=sale`;
                url += `&clientTransactionId=${line.transaction_id}`;
                url += `&ISV_currencyCode=${line.currency.iso_numeric.toString()}`;
                url += `&ISV_merchantId=${line.transaction_id}/${pos.session.id}`;
                url += `&tipAmount=0`;
                url += `&paymentMethod=CardPresent`;

                if (order.partner) {
                    url += `&ISV_customerTrns=${order.partner.name}-${order.partner.email}`;
                }
            }

            window.open(url, "_self");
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
        const isAndroid = navigator.userAgent.toLowerCase().includes("android");
        const usingApp = window.localStorage.getItem("vivawallet_app_answer") === "true";
        const isVivaMethod = line.payment_method_id.payment_provider === "viva_com";

        return isAndroid && usingApp && isVivaMethod;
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
        start,
        abort,
        isIntegrated,
        resetIntegration,
        hasRefused,
        forgetIntegration,
    };
};
