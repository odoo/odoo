import { FeedbackScreen } from "@point_of_sale/app/screens/feedback_screen/feedback_screen";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

patch(FeedbackScreen.prototype, {
    async _afterWaitFinished() {
        await super._afterWaitFinished();
        const order = this.currentOrder;
        if (!order.isFbrUnsuccessful()) {
            return;
        }
        // Stay until the cashier has read the error.
        this.stopAutomaticSkip();
        this.dialog.add(AlertDialog, {
            title: _t("FBR Error"),
            body: _t(
                "The order was not sent to the FBR. To send it again, go to Orders > Details > Send to FBR.\n\n%s",
                order.l10n_pk_edi_pos_error
            ),
        });
    },
});
