import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { GeneratePrinterData } from "@point_of_sale/app/utils/printer/generate_printer_data";

/**
 * This class is a JS copy of the class PosOrderReceipt in Python.
 */
patch(GeneratePrinterData.prototype, {
    generateReceiptData() {
        const data = super.generateReceiptData(...arguments);

        if (this.order.isInCompany) {
            data.conditions.code_in = this.order.isInCompany;
            data.extra_data.l10n_in_hsn_summary = this.order._prepareL10nInHsnSummary();
        }

        return data;
    },

    generateComboLineStrings(comboParent) {
        if (!this.order.isInCompany) {
            return super.generateComboLineStrings(...arguments);
        }
        return comboParent.combo_line_ids.map((childLine) => {
            const hsnCode = childLine.l10n_in_hsn_code || childLine.product_id?.l10n_in_hsn_code;
            const hsnLabel = hsnCode ? ` (${_t("HSN Code: %s", hsnCode)})` : "";
            const childLineName = `${childLine.qty} ${childLine.full_product_name}${hsnLabel}`;
            return childLine.customer_note
                ? `${childLineName}${_t("(Note: %s)", childLine.customer_note)}`
                : childLineName;
        });
    },
});
