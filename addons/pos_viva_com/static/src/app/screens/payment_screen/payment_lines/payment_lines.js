import { PaymentScreenPaymentLines } from "@point_of_sale/app/screens/payment_screen/payment_lines/payment_lines";
import { patch } from "@web/core/utils/patch";
import { useVivaApp } from "@pos_viva_com/app/hooks/use_viva_app";
import { _t } from "@web/core/l10n/translation";
import { setVivaAppEnabled } from "@pos_viva_com/app/utils/viva_app";

patch(PaymentScreenPaymentLines.prototype, {
    setup() {
        super.setup();
        this.vivaApp = useVivaApp();
    },

    /**
     * This function is used to abort a payment already sent to the
     * Viva Wallet app through the android intention system
     *
     * @param {Object} line
     */
    abort(line) {
        const baseUrl = window.location.origin;
        const callbackPath = `/pos_viva_com/${this.pos.config.id}/abort/${line.pos_order_id.uuid}`;
        const callbackLink = `${baseUrl}${callbackPath}`;
        const url =
            "vivapayclient://pay/v1" +
            "?appId=com.odoo.mobile" +
            "&action=abort" +
            `&callback=${callbackLink}`;
        this.props.deleteLine(line.uuid);
        setVivaAppEnabled(false);
        window.open(url, "_self");
    },

    getPaymentActionState(line) {
        if (this.vivaApp.use(line.payment_method_id) && !line.isDone()) {
            return {
                id: "viva_continue_app",
                title: _t("Continue on Viva app"),
                icon: "smartphone",
                actions: [
                    {
                        id: "viva_use_terminal",
                        label: _t("Use terminal instead"),
                        title: _t("Stop using the Viva app on this device"),
                        action: () => {
                            this.abort(line);
                        },
                        severity: "warning",
                    },
                ],
            };
        }
        return super.getPaymentActionState(...arguments);
    },
});
