import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { isKioskQrph, PaymentQrph } from "@l10n_ph_pos_self_order_qrph_maya/app/utils/payment_qrph";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { onWillUnmount } from "@odoo/owl";

const { Duration } = luxon;

patch(PaymentPage.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.qrphCountdown = null;
        this.state.qrphChecking = false;
        this.state.qrphShortPayment = null;
        this._qrphTimerHandle = null;
        this._qrphPayment = null;
        onWillUnmount(() => this._stopQrphTimer());
    },

    isKioskQrph() {
        return isKioskQrph(this.selectedPaymentMethod);
    },

    get showQrCode() {
        if (this.isKioskQrph()) {
            return !!this.state.qrCode;
        }
        return super.showQrCode;
    },

    formattedQrphCountdown() {
        return Duration.fromObject({ seconds: this.state.qrphCountdown }).toFormat("m:ss");
    },

    async back() {
        if (this.state.qrCode && this._qrphPayment) {
            // The customer may have paid before leaving. Stay if so, or while we don't know yet.
            if (this.state.qrphChecking || (await this._verifyQrphPayment())) {
                return;
            }
        }
        await super.back(...arguments);
    },

    async startPayment() {
        const paymentMethod = this.selectedPaymentMethod;
        if (!isKioskQrph(paymentMethod)) {
            await super.startPayment(...arguments);
            return;
        }

        this.state.qrCode = null;
        this.state.qrphShortPayment = null;
        this.state.paymentCancelled = false;
        this.selfOrder.paymentError = false;
        this._stopQrphTimer();
        this._qrphPayment = null;

        // The transaction is generated for the order, so the order has to exist before asking.
        const order = await this.selfOrder.sendDraftOrderToServer();
        if (!order) {
            this.selfOrder.paymentError = true;
            return;
        }

        const payment = new PaymentQrph(this.selfOrder, paymentMethod, order);
        try {
            this.state.qrCode = await payment.createQrCode();
        } catch (error) {
            this.selfOrder.handleErrorNotification(error);
            this.selfOrder.paymentError = true;
            return;
        }

        if (!this.state.qrCode) {
            // A transaction generated earlier was paid after all: the order is settled and its
            // confirmation comes over the bus, so there is nothing left to put on screen.
            return;
        }

        this._qrphPayment = payment;
        this.state.qrphShortPayment = payment.shortPayment;
        this._startQrphTimer(payment.deadline);
    },

    /**
     * Have the server check with Maya, for the customer who paid and is still looking at the QR
     * code.
     *
     * Maya does not tell us when a transaction is paid, so this is what takes the kiosk to the
     * receipt.
     */
    async checkQrphPayment() {
        if (this.state.qrphChecking || !this._qrphPayment) {
            return;
        }
        // Nothing left to do if the order is paid, or if the check failed.
        if ((await this._verifyQrphPayment()) !== false) {
            return;
        }
        if (!this.state.qrphShortPayment) {
            this.selfOrder.notification.add(
                _t("Scan the QR code with your banking application, and we will check again."),
                { title: _t("No payment received yet"), type: "warning" }
            );
        }
        // Maya honours the transaction well past the countdown, so the customer keeps the QR
        // code on screen and is given the time to pay it rather than a second one to scan.
        this._qrphPayment.restartCountdown();
        this._startQrphTimer(this._qrphPayment.deadline);
    },

    /**
     * @returns {Promise<boolean|undefined>} whether the order is paid, or `undefined` if the
     *      check failed. A paid order gets its confirmation over the bus.
     */
    async _verifyQrphPayment() {
        this.state.qrphChecking = true;
        try {
            const paid = await this._qrphPayment.verify();
            this.state.qrphShortPayment = this._qrphPayment.shortPayment;
            return paid;
        } catch (error) {
            this.selfOrder.handleErrorNotification(error);
        } finally {
            this.state.qrphChecking = false;
        }
    },

    _startQrphTimer(deadline) {
        this._stopQrphTimer();
        if (!deadline) {
            return;
        }
        const tick = () => {
            const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
            this.state.qrphCountdown = remaining;
            if (remaining <= 0) {
                clearInterval(this._qrphTimerHandle);
                this._qrphTimerHandle = null;
                // The customer may have paid without asking us to check.
                if (!this.state.qrphChecking) {
                    this._verifyQrphPayment();
                }
            }
        };
        tick();
        this._qrphTimerHandle = setInterval(tick, 1000);
    },

    _stopQrphTimer() {
        if (this._qrphTimerHandle) {
            clearInterval(this._qrphTimerHandle);
            this._qrphTimerHandle = null;
        }
        this.state.qrphCountdown = null;
    },
});
