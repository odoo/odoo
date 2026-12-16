import {
    ConfirmationDialog,
    confirmationDialogProps,
} from "@web/core/confirmation_dialog/confirmation_dialog";
import { props, t, useEffect } from "@odoo/owl";

export class ForcePaymentDialog extends ConfirmationDialog {
    props = props({ ...confirmationDialogProps, line: t.object() });

    setup() {
        super.setup();
        useEffect(() => {
            if (["done", "retry"].includes(this.props.line.payment_status)) {
                this.props.close();
            }
        });
    }
}
