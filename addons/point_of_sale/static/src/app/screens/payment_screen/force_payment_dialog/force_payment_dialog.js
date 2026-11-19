import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useEffect, useState } from "@odoo/owl";

export class ForcePaymentDialog extends ConfirmationDialog {
    static props = { ...ConfirmationDialog.props, line: Object };

    setup() {
        super.setup();
        const line = useState(this.props.line);
        useEffect(
            (status) => {
                if (["done", "retry"].includes(status)) {
                    this.props.close();
                }
            },
            () => [line.payment_status]
        );
    }
}
