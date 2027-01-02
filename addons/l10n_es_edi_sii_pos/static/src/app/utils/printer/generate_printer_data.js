import { patch } from "@web/core/utils/patch";
import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";

/**
 * This class is a JS copy of the class PosOrderReceipt in Python.
 */
patch(GeneratePrinterData.prototype, {
    generateReceiptData() {
        const data = super.generateReceiptData(...arguments);

        if (this.company.l10n_es_sii_required) {
            data.extra_data.sii_ticket_name = this.getSiiTicketName();
            data.conditions.has_account_move = Boolean(this.order.to_invoice);
        }

        return data;
    },

    getSiiTicketName() {
        const order = this.order;
        if (order.to_invoice) {
            return order.account_move?.name || "";
        }
        if (order.sequence_number) {
            return `${order.config.id}/${String(order.sequence_number).padStart(6, "0")}`;
        }
        return "";
    },
});
