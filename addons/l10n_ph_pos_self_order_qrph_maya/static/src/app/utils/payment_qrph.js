import { generateQRCodeDataUrl } from "@point_of_sale/utils";
import { rpc } from "@web/core/network/rpc";

export function isKioskQrph(paymentMethod) {
    return (
        paymentMethod?.payment_method_type === "bank_qr_code" &&
        paymentMethod?.qr_code_method === "ph_qrph_maya"
    );
}

export class PaymentQrph {
    /**
     * @param {Object} selfOrder - the `SelfOrder` service
     * @param {Object} paymentMethod - the `pos.payment.method` being paid with
     * @param {Object} order - the `pos.order` being paid, already sent to the server
     */
    constructor(selfOrder, paymentMethod, order) {
        this.selfOrder = selfOrder;
        this.paymentMethod = paymentMethod;
        this.order = order;
        // How long the server gives the customer to scan the QR code, in seconds.
        this.expiresIn = null;
        this.deadline = null;
        // What Maya received for the order when it was not enough to pay it, to tell the customer.
        this.shortPayment = null;
    }

    /**
     * Ask Maya for a QRPH transaction and note how long the kiosk gives the customer to scan its
     * QR code.
     *
     * Nothing is polled afterwards: Maya does not tell us when the transaction is paid, so the
     * customer asks for a check with `verify`, and the server settles the order and pushes the
     * confirmation over the bus.
     *
     * @return {string|null} the QR code as a data URL, ready to be displayed, or `null` if a
     *      transaction generated earlier turned out to be paid, leaving nothing left to show.
     */
    async createQrCode() {
        const { paid, qr_content, expires_in, short_payment } = await this._call(
            "l10n_ph_kiosk_qrph_create_payment"
        );
        if (paid) {
            return null;
        }
        this.shortPayment = short_payment || null;
        this.expiresIn = expires_in;
        this.restartCountdown();
        return generateQRCodeDataUrl(qr_content, { width: 400, height: 400 });
    }

    /**
     * Give the customer the whole time again to scan the QR code on screen.
     */
    restartCountdown() {
        this.deadline = Date.now() + this.expiresIn * 1000;
    }

    /**
     * Have the server ask Maya about the transactions generated for this order.
     *
     * This is what takes the customer who has paid from the QR code to the receipt.
     *
     * @return {boolean} whether the order came out of it paid
     */
    async verify() {
        const { paid, short_payment } = await this._call("l10n_ph_kiosk_qrph_verify_payment");
        this.shortPayment = short_payment || null;
        return paid;
    }

    async _call(action) {
        return await rpc(
            `/kiosk/payment_method_action/${action}`,
            {
                access_token: this.selfOrder.access_token,
                args: [[this.paymentMethod.id], this.order.uuid],
                kwargs: {},
            },
            { silent: true }
        );
    }
}
