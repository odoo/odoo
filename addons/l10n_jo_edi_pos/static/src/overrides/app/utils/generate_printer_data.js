import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";
import { patch } from "@web/core/utils/patch";

/**
 * This class is a JS copy of the class PosOrderReceipt in Python.
 */
patch(GeneratePrinterData.prototype, {
    generateReceiptData() {
        const data = super.generateReceiptData(...arguments);
        if (this.order.company.country_id?.code === "JO") {
            data.extra_data.l10n_jo_edi_pos_qr = this.generateQrCode(this.order.l10n_jo_edi_pos_qr);
        }
        return data;
    },
});
