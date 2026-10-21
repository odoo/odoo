import { patch } from "@web/core/utils/patch";
import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { _t } from "@web/core/l10n/translation";
import { generateQRCodeDataUrl } from "@point_of_sale/utils";

patch(PaymentPage.prototype, {
    get showQrCode() {
        return (
            super.showQrCode ||
            (this.selectedPaymentIsOnline && this.selfOrder.config.self_ordering_mode === "kiosk")
        );
    },
    get paymentMethods() {
        if (this.selfOrder.config.self_ordering_mode === "mobile") {
            return [this.selfOrder.config.self_order_online_payment_method_id].filter(Boolean);
        }
        return super.paymentMethods;
    },
    getPaymentMethodDisplay(paymentMethod) {
        if (paymentMethod.type !== "online") {
            return super.getPaymentMethodDisplay(paymentMethod);
        }
        const isKiosk = this.selfOrder.config.self_ordering_mode === "kiosk";
        return {
            icon: "smartphone",
            hint: isKiosk ? _t("Scan the QR code with your phone") : "",
        };
    },
    async startPayment() {
        let order = this.selfOrder.currentOrder;
        const pm = this.selectedPaymentMethod;
        const device = this.selfOrder.config.self_ordering_mode;

        if (!pm || pm.type !== "online") {
            return super.startPayment(...arguments);
        } else {
            order = await this.selfOrder.sendDraftOrderToServer();
        }

        this.state.qrCode = null;
        this.state.paymentCancelled = false;
        this.selfOrder.paymentError = false;
        if (device === "kiosk") {
            const url = this.selfOrder.getOnlinePaymentUrl(order, false);
            this.generateQrcodeImg(url);
        } else {
            this.checkAndOpenPaymentPage(order);
        }
    },
    get selectedPaymentIsOnline() {
        const paymentMethods = this.selectedPaymentMethod;
        return paymentMethods && paymentMethods.type === "online";
    },
    generateQrcodeImg(url) {
        this.state.qrCode = generateQRCodeDataUrl(url);
    },
    async checkAndOpenPaymentPage(order) {
        if (order.state === "draft") {
            // Synchronize the latest order data with IndexedDB before navigating away.
            await this.selfOrder.data.synchronizeLocalDataInIndexedDB(order);

            const onlinePaymentUrl = this.selfOrder.getOnlinePaymentUrl(order, true);
            window.open(onlinePaymentUrl, "_self");
        } else {
            this.selfOrder.notification.add(
                _t("The current order cannot be paid (maybe it is already paid)."),
                { type: "danger" }
            );
        }
    },
});
