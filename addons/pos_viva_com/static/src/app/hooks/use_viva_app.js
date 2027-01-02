import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { location } from "@web/core/browser/browser";
import { isAndroid } from "@web/core/browser/feature_detection";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { roundPrecision } from "@web/core/utils/numbers";
import { _t } from "@web/core/l10n/translation";
import { getPaymentMismatchErrorMessage } from "../utils/error_messages";

/**
 * How the Viva.com app is opened and where it sends its result back.
 */
export const vivaAppRequest = {
    isAvailable() {
        return isAndroid();
    },

    async callback(path) {
        return `${location.origin}${path}`;
    },

    options() {
        return { show_receipt: true, show_transaction_result: true, show_rating: true };
    },

    async open(url) {
        window.open(url, "_self");
    },
};

export const reportVivaAppFailure = (dialog, lines, message) => {
    for (const line of lines) {
        line.pos_order_id.removePaymentline(line);
    }
    dialog.add(AlertDialog, {
        title: _t("Viva Wallet Payment Error"),
        body: _t(
            "Please note that your order has not been finalized, try again or choose another payment method. (%s)",
            message
        ),
    });
};

/**
 * This hook is used to handle the Viva Wallet app integration in the POS.
 * API documentation: https://developer.viva.com/apis-for-point-of-sale/card-terminal-apps/android-app/sale/
 */
export const useVivaApp = () => {
    const pos = usePos();
    const dialog = useService("dialog");

    /**
     * This function determines if the payment method is a Viva Wallet and
     * if the device should use the Viva Wallet app to process the payment.
     *
     * @param {Object} pm - The payment method object.
     */
    const use = (pm) => vivaAppRequest.isAvailable() && pm.payment_provider === "viva_com";

    const process = () => {
        const urlParams = new URLSearchParams(window.location.search);
        const error = urlParams.get("viva_com_error");
        if (error === "mismatch") {
            const msg = getPaymentMismatchErrorMessage(Object.fromEntries(urlParams));
            dialog.add(AlertDialog, {
                title: _t("Viva.com Payment Error"),
                body: msg,
            });
        } else if (error === "failed") {
            const failedLines = (pos.getOrder()?.payment_ids || []).filter(
                (line) =>
                    line.payment_method_id.payment_provider === "viva_com" &&
                    line.payment_status === "error"
            );
            reportVivaAppFailure(dialog, failedLines, urlParams.get("message"));
        }
        if (error) {
            window.history.replaceState({}, document.title, location.pathname);
        }
    };

    /**
     * This function is used to abort a payment already sent to the
     * Viva Wallet app through the android intention system
     *
     * @param {Object} line
     */
    const abort = async (line) => {
        try {
            const callbackLink = await vivaAppRequest.callback(
                `/pos_viva_com/${pos.config.id}/abort/${line.pos_order_id.uuid}`
            );
            const url =
                "vivapayclient://pay/v1" +
                "?appId=com.odoo.mobile" +
                "&action=abort" +
                `&callback=${callbackLink}`;
            await vivaAppRequest.open(url);
        } catch {
            dialog.add(AlertDialog, {
                title: _t("Viva Wallet Payment Error"),
                body: _t("Could not open the Viva.com app to abort the payment."),
            });
        }
    };

    /**
     * Viva.com order code of the payment being refunded, false when the refunded
     * order was not paid with Viva.com or the code can't be retrieved.
     *
     * @param {Object} order - The refund order.
     * @param {Number} amount - The amount to refund.
     */
    const getRefundedOrderCode = async (order, amount) => {
        const refundedOrder = order.lines[0]?.refunded_orderline_id?.order_id;
        const refundedPayment = refundedOrder?.payment_ids.find(
            (payment) =>
                payment.payment_method_id.payment_provider === "viva_com" &&
                payment.transaction_id &&
                payment.amount >= amount
        );
        if (!refundedPayment) {
            return false;
        }
        return await pos.data.silentCall("pos.payment", "viva_com_get_order_code", [
            [refundedPayment.id],
        ]);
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
        const order = pos.getOrder();
        const addResult = order.addPaymentline(paymentMethod);
        if (!addResult.status) {
            dialog.add(AlertDialog, { title: _t("Oh snap !"), body: addResult.data });
            return;
        }
        const line = addResult.data;
        try {
            line.viva_com_session_id = line.uuid;
            await pos.syncAllOrders({ orders: [order], throw: true });
            await pos.data.synchronizeLocalDataInIndexedDB();

            const callbackLink = await vivaAppRequest.callback(
                `/pos_viva_com/${pos.config.id}/payment/${order.uuid}`
            );

            let url =
                "vivapayclient://pay/v1" +
                "?appId=com.odoo.mobile" +
                `&amount=${roundPrecision(Math.abs(line.amount * 100))}` +
                Object.entries(vivaAppRequest.options())
                    .map(([key, value]) => `&${key}=${value}`)
                    .join("") +
                `&callback=${callbackLink}` +
                `&clientTransactionId=${line.viva_com_session_id}`;

            if (isRefund) {
                const orderCode = await getRefundedOrderCode(order, Math.abs(line.amount));
                if (orderCode) {
                    url += "&action=cancel";
                    url += `&orderCode=${orderCode}`;
                } else {
                    url += `&action=unreferenced_refund`;
                }
            } else {
                url += `&action=sale`;
                url += `&tipAmount=0`;
                url += `&paymentMethod=CardPresent`;
            }

            line.setPaymentStatus("waitingCard");
            await vivaAppRequest.open(url);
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
        return abort(line);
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
