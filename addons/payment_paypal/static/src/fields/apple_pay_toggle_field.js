import { usePlugin } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import {
    BooleanToggleField,
    booleanToggleField,
} from "@web/views/fields/boolean_toggle/boolean_toggle_field";

const APPLE_PAY_DOCUMENTATION_URL = "https://www.odoo.com/documentation/latest/applications/"
    + "finance/payment_providers/paypal.html#apple-pay-setup";

export class PaypalApplePayToggleField extends BooleanToggleField {
    setup() {
        super.setup();
        this.dialogPlugin = usePlugin(DialogPlugin);
    }

    /**
     * Inform the user that the web domain must be registered on PayPal when enabling Apple Pay.
     *
     * @override
     * @param {boolean} newValue
     */
    async onChange(newValue) {
        await super.onChange(newValue);
        const isPaypalApplePay = this.props.record.data.code === "apple_pay"
            && this.props.record.model.root.data.code === "paypal";
        if (newValue && isPaypalApplePay) {
            this.dialogPlugin.add(ConfirmationDialog, {
                title: _t("Register your domain on PayPal"),
                body: _t("Register your website domain on PayPal to accept Apple Pay payments."),
                confirmLabel: _t("Open documentation"),
                confirm: () => window.open(APPLE_PAY_DOCUMENTATION_URL, "_blank"),
                cancelLabel: _t("Close"),
                cancel: () => {},
            });
        }
    }
}

export const paypalApplePayToggleField = {
    ...booleanToggleField,
    component: PaypalApplePayToggleField,
    fieldDependencies: [{ name: "code", type: "char" }],
};

registry.category("fields").add("paypal_apple_pay_toggle", paypalApplePayToggleField);
