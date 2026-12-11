import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";
import { useVivaApp } from "../../hooks/use_viva_app";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

patch(PaymentScreen.prototype, {
    setup() {
        super.setup(...arguments);

        this.vivaApp = useVivaApp(this.onClickValidate.bind(this));
        this.integrated = () => window.localStorage.getItem("vivawallet_app_answer") === "true";
    },
    async onClickValidate(args = {}) {
        const validationOptions = this.pos.getValidationOrderOptions(args);
        const fastPaymentMethod = validationOptions.fastPaymentMethod;
        if (fastPaymentMethod && this.vivaApp.use(fastPaymentMethod)) {
            await this.addNewPaymentLine(fastPaymentMethod);
            return;
        }
        return super.onClickValidate(...arguments);
    },
    async addNewPaymentLine(pm, args = {}) {
        if (this.vivaApp.use(pm)) {
            let previousAnswer = window.localStorage.getItem("vivawallet_app_answer");
            if (previousAnswer === null) {
                previousAnswer = await new Promise((resolve) =>
                    this.dialog.add(ConfirmationDialog, {
                        title: _t("Viva Wallet Application"),
                        body: _t(
                            "Is the vivawallet application installed on your device? If so, the payment will initialize directly from it."
                        ),
                        cancelLabel: _t("No"),
                        confirmLabel: _t("Yes"),
                        confirm: () => {
                            window.localStorage.setItem("vivawallet_app_answer", true);
                            resolve("true");
                        },
                        cancel: () => {
                            window.localStorage.setItem("vivawallet_app_answer", false);
                            resolve("false");
                        },
                    })
                );
            }

            if (previousAnswer === "true") {
                for (const lineUuid of this.currentOrder.payment_ids.map((line) => line.uuid)) {
                    const paymentLine = this.currentOrder.getPaymentlineByUuid(lineUuid);
                    if (this.vivaApp.use(paymentLine.payment_method_id) && !paymentLine.isDone()) {
                        paymentLine.delete();
                    }
                }

                const result = await super.addNewPaymentLine(pm, args);
                if (result) {
                    this.sendPaymentRequest(this.selectedPaymentLine);
                }
                return result;
            }
        }

        return await super.addNewPaymentLine(pm, args);
    },
    deletePaymentLine(lineUuid) {
        const line = this.currentOrder.getPaymentlineByUuid(lineUuid);
        if (!this.vivaApp.use(line.payment_method_id) && !this.integrated()) {
            return super.deletePaymentLine(lineUuid);
        }

        this.currentOrder.removePaymentline(line);
    },
    async sendPaymentRequest(line) {
        if (this.vivaApp.use(line.payment_method_id) && this.integrated()) {
            this.vivaApp.start(line, this.isRefundOrder);
            return;
        }
        return await super.sendPaymentRequest(...arguments);
    },
    async sendPaymentCancel(line) {
        if (this.vivaApp.use(line.payment_method_id) && this.integrated()) {
            return;
        }
        return await super.sendPaymentCancel(...arguments);
    },
});
