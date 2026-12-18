import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PosStore } from "@point_of_sale/app/services/pos_store";

patch(PosStore.prototype, {
    async setup() {
        await super.setup(...arguments);
        this.handleBancontactPayNotification = this.handleBancontactPayNotification.bind(this);
        this.data.connectWebSocket(
            "BANCONTACT_PAY_PAYMENTS_NOTIFICATION",
            this.handleBancontactPayNotification
        );
    },

    async handleBancontactPayNotification({ bancontact_id, bancontact_status }) {
        const paymentline = this.models["pos.payment"].find(
            (line) => line.bancontact_id === bancontact_id
        );
        if (!paymentline || paymentline.isDone()) {
            return;
        }

        const order = paymentline.pos_order_id;
        if (!order || order.finalized) {
            return;
        }

        const currentOrder = this.getOrder();

        // --- SUCCEEDED ---
        if (bancontact_status === "SUCCEEDED") {
            paymentline.setPaymentStatus("done");
            paymentline.qr_code = null;

            if (!this.isOrderDisplayed(order)) {
                await this.handleTerminalPaymentResult(order, true);
                return;
            }

            // Close QR code if currently displayed
            if (paymentline.uuid === this.qrCode?.paymentline.uuid) {
                this.closeQrCode();
            }

            // Notify only if another payment line is selected
            if (paymentline.uuid !== currentOrder.getSelectedPaymentline()?.uuid) {
                this.notification.add(_t("Payment received"), { type: "success" });
            }
            await this.autoValidateOrder({ order });
            return;
        }

        // --- FAILED ---
        if (
            paymentline.payment_status !== "retry" &&
            ["AUTHORIZATION_FAILED", "FAILED", "EXPIRED", "CANCELLED"].includes(bancontact_status)
        ) {
            paymentline.setPaymentStatus("retry");
            paymentline.bancontact_id = null;
            paymentline.qr_code = null;

            // Close QR code if currently displayed
            if (paymentline.uuid === this.qrCode?.paymentline.uuid) {
                this.closeQrCode();
            }

            if (!this.isOrderDisplayed(order)) {
                order.uiState.terminalPaymentError =
                    this.getBancontactErrorMessage(bancontact_status);
                await this.handleTerminalPaymentResult(order, false);
                return;
            }
            this.notification.add(this.getBancontactErrorMessage(bancontact_status), {
                type: "warning",
            });
            return;
        }
    },

    getBancontactErrorMessage(status) {
        if (status === "EXPIRED") {
            return _t("Payment expired");
        }
        if (status === "CANCELLED") {
            return _t("Payment cancelled");
        }
        return _t("Payment failed");
    },
});
