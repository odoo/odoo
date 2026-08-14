<<<<<<< 089ea3e3188ca030945a33043bb1f94867ff88dd
import { InvoiceButton } from "@point_of_sale/app/screens/ticket_screen/invoice_button/invoice_button";
import { patch } from "@web/core/utils/patch";

patch(InvoiceButton.prototype, {
    async _downloadInvoice(orderId) {
        if (this.pos.company.country_id?.code === "SA") {
            // PDF was deferred at checkout to avoid blocking on wkhtmltopdf.
            // Generate it now on demand before downloading so the user gets
            // the real signed invoice and not the proforma fallback.
            const orderData = (
                await this.pos.data.read("pos.order", [orderId], [], { load: false })
            )[0];
            const accountMoveId = orderData?.raw?.account_move;
            if (accountMoveId) {
                await this.pos.data.call("account.move", "l10n_sa_pos_ensure_invoice_pdf", [
                    accountMoveId,
                ]);
            }
        }
        return super._downloadInvoice(...arguments);
    },
});
||||||| 3aea9b0f8463621fef5543c437c96de0abe5edf4
=======
/** @odoo-module */

import { InvoiceButton } from "@point_of_sale/app/screens/ticket_screen/invoice_button/invoice_button";
import { patch } from "@web/core/utils/patch";

patch(InvoiceButton.prototype, {
    async _downloadInvoice(orderId) {
        if (this.pos.isSACompany) {
            // The PDF is not generated at checkout. Generate it before downloading so the
            // user gets the real invoice and not the proforma fallback.
            const [orderData] = await this.orm.read("pos.order", [orderId], ["account_move"], {
                load: false,
            });
            if (orderData?.account_move) {
                await this.orm.call("account.move", "l10n_sa_pos_ensure_invoice_pdf", [
                    orderData.account_move,
                ]);
            }
        }
        return super._downloadInvoice(...arguments);
    },
});
>>>>>>> ddc4d93dc4cdff2ff4b7c753302cb1ccef9de17d
