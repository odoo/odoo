import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";
import { accountTaxHelpers } from "@account/helpers/account_tax";
import { formatMonetary } from "@web/views/fields/formatters";

patch(PosOrder.prototype, {
    get isInCompany() {
        return this.company.country_id?.code === "IN";
    },
    _prepareL10nInHsnSummary() {
        const company = this.company;
        const orderLines = this.lines;

        // If each line is negative, we assume it's a refund order.
        // It's a normal order if it doesn't contain a line (useful for pos_settle_due).
        // TODO: Properly differentiate refund orders from normal ones.
        const documentSign = this.isRefund ? -1 : 1;
        const baseLines = orderLines.map((line) =>
            accountTaxHelpers.prepare_base_line_for_taxes_computation(
                line,
                line.prepareBaseLineForTaxesComputationExtraValues({
                    quantity: documentSign * line.qty,
                })
            )
        );
        accountTaxHelpers.add_tax_details_in_base_lines(baseLines, company);
        accountTaxHelpers.round_base_lines_tax_details(baseLines, company);
        const hsnSummary = accountTaxHelpers.l10n_in_get_hsn_summary_table(baseLines, false);
        if (hsnSummary) {
            for (const item of hsnSummary.items) {
                for (const key of [
                    "tax_amount_igst",
                    "tax_amount_cgst",
                    "tax_amount_sgst",
                    "tax_amount_cess",
                ]) {
                    item[key] = formatMonetary(item[key], {
                        currencyId: this.currency.id,
                    });
                }
            }
        }
        return hsnSummary;
    },
    get l10nInB2cInvoiceNumber() {
        if (this.sequence_number <= 0) {
            return false;
        }
        const prefix = this.isRefund || this.amount_total < 0 ? "R" : "";
        return `${prefix}${this.config_id.id}/${this.sequence_number}`;
    },
});
