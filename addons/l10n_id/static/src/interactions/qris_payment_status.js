import { location } from "@web/core/browser/browser";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

export class QrisPaymentStatus extends Interaction {
    static selector = "#invoice_content[data-l10n-id-qris-invoice-id]";

    setup() {
        // QRIS codes are valid for 30 minutes
        this.deadline = Date.now() + 30 * 60 * 1000;
        this.schedulePoll();
    }

    schedulePoll() {
        if (Date.now() < this.deadline) {
            this.waitForTimeout(() => this.poll(), 5000);
        }
    }

    fetchStatus(route) {
        return rpc(route, { access_token: this.el.dataset.accessToken }, { silent: true });
    }

    async shouldReload() {
        return this.fetchStatus(`/l10n_id/qris/status/${this.el.dataset.l10nIdQrisInvoiceId}`);
    }

    async poll() {
        if (await this.waitFor(this.shouldReload()).catch(() => false)) {
            // The payment is registered, reload to display the paid status
            location.reload();
        } else {
            this.schedulePoll();
        }
    }
}

registry.category("public.interactions").add("l10n_id.qris_payment_status", QrisPaymentStatus);
