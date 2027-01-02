import { QrisPaymentStatus } from "@l10n_id/interactions/qris_payment_status";
import { registry } from "@web/core/registry";

export class QrisTransactionStatus extends QrisPaymentStatus {
    static selector = "[data-l10n-id-qris-tx-id]";

    setup() {
        super.setup();
        this.deadline = Infinity;
    }

    async shouldReload() {
        return (
            document.visibilityState === "visible" &&
            this.fetchStatus(
                `/l10n_id_payment_custom/qris/status/${this.el.dataset.l10nIdQrisTxId}`
            )
        );
    }
}

registry
    .category("public.interactions")
    .add("l10n_id_payment_custom.qris_transaction_status", QrisTransactionStatus);
