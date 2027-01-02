import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

/**
 * Implement this interface to support a new payment method in the POS:
 *
 * import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
 * class MyPayment extends PaymentInterface {}
 *
 * To connect the interface to the right payment methods register it:
 *
 * import { registry } models from "@web/core/registry";
 * registry.category("pos_payment_providers").add("my_payment", MyPayment);
 *
 * my_payment is the technical name of the added selection in payment_provider
 *
 * If necessary new fields can be loaded on any model:
 * by overriding the loader_params of the models in the back end
 * in the `pos.session` model
 */
export class PaymentInterface {
    constructor(pos, payment_method_id) {
        this.setup(pos, payment_method_id);
    }

    setup(pos, payment_method_id) {
        this.env = pos.env;
        this.pos = pos;
        this.notification = pos.notification;
        this.orm = pos.data.orm;
        this.dialog = pos.dialog;
        this.payment_method_id = payment_method_id;
        this.supports_refunds = true;
    }

    /**
     * This getter is used for cash machines to display the amount
     * of money that has been inserted in real time. If a number is
     * returned, it will be shown as a formatted currency in the
     * payment line display.
     *
     * @returns {number | null}
     */
    get amountInserted() {
        return null;
    }

    /**
     * Called when a user clicks the "Send" button in the
     * interface. This should initiate a payment request and return a
     * Promise that resolves when the final status of the payment line
     * is set with setPaymentStatus.
     *
     * For successful transactions setReceiptInfo() should be used
     * to set info that should to be printed on the receipt. You
     * should also set card_type and transaction_id on the line for
     * successful transactions.
     *
     * @param {Object} line - The payment line object
     * @returns {Promise} resolved with a boolean that is false when
     * the payment should be retried. Rejected when the status of the
     * paymentline will be manually updated.
     */
    async sendPaymentRequest(line) {}

    /**
     * Called when a user removes a payment line that's still waiting
     * on send_payment_request to complete. Should execute some
     * request to ensure the current payment request is
     * cancelled. This is not to refund payments, only to cancel
     * them. The payment line being cancelled will be deleted
     * automatically after the returned promise resolves.
     *
     * @param {Object} line - The payment line object
     * @returns {Promise}
     */
    async sendPaymentCancel(line) {}

    onForceDone() {}

    getProcessingLine() {
        return this.pos.models["pos.payment"].find(
            (line) => line.payment_method_id.id === this.payment_method_id.id && line.isProcessing()
        );
    }

    // For an answer whose request is no longer awaited, e.g. received after a page reload
    async handleLostPaymentResponse(line, isPaymentSuccessful) {
        const isSuccessful = line.handlePaymentResponse(isPaymentSuccessful);
        if (
            line.isProcessing() ||
            line.pos_order_id.finalized ||
            !this.pos.handleTerminalPaymentResult
        ) {
            return isSuccessful;
        }
        await this.pos.handleTerminalPaymentResult(line.pos_order_id, isSuccessful);
        return isSuccessful;
    }

    get paymentErrorTitle() {
        return _t("Payment Error");
    }

    // Self-order has no isOrderDisplayed: its order is always the one on screen
    isPaymentOrderDisplayed(line) {
        return !line || !this.pos.isOrderDisplayed || this.pos.isOrderDisplayed(line.pos_order_id);
    }

    showPaymentError(
        message,
        { title = this.paymentErrorTitle, line = this.getProcessingLine() } = {}
    ) {
        if (!this.isPaymentOrderDisplayed(line)) {
            line.pos_order_id.uiState.terminalPaymentError = message;
            return;
        }
        this.dialog.add(AlertDialog, { title, body: message });
    }

    /**
     * Called when the payment screen in the POS is closed (by
     * e.g. clicking the "Back" button). Could be used to cancel in
     * progress payments.
     */
    close() {}

    /**
     * This method is a helper for the payment terminal to
     * subscribe to its corresponding bus messages in the backend,
     * enabling webhook payment confirmations.
     *
     * @param {string} channel - The message channel to subscribe to
     * @param {(message) => void} callback - The callback to run
     */
    connectWebSocket(channel, callback) {
        if (!this.pos.data.channels.some((channelInfo) => channelInfo.channel === channel)) {
            this.pos.data.connectWebSocket(channel, callback);
        }
    }

    /**
     * This wraps calls to actions on the `pos.payment.method` model.
     * It should always be used instead of calling the ORM directly, so
     * that it can be overridden in e.g. `pos_self_order`.
     *
     * @param {string} method - The action to call on `pos.payment.method`
     * @param {any[]} args - The action args to send
     * @param {Record<string, any>} [kwargs] - The action kwargs to send
     */
    async callPaymentMethod(method, args, kwargs = {}) {
        return await this.orm.silent.call("pos.payment.method", method, args, kwargs);
    }

    /**
     * Return true if the amount that was authorized can be modified,
     * false otherwise
     * @param {string} uuid - The id of the paymentline
     */
    canBeAdjusted(uuid) {
        return false;
    }

    /**
     * Called when the amount authorized by a payment request should
     * be adjusted to account for a new order line, it can only be called if
     * canBeAdjusted returns True
     * @param {string} uuid - The id of the paymentline
     */
    sendPaymentAdjust(uuid) {}
}
