import { patch } from "@web/core/utils/patch";

import { PosOrder } from "@point_of_sale/app/models/pos_order";

const GENERIC_NIF = "999999990";

patch(PosOrder.prototype, {
    isPortugueseCompany() {
        return this.company.account_fiscal_country_id?.code === "PT";
    },

    /**
     * No customer, or one without a NIF or with the generic one, which is never printed (Despacho
     * 8632/2014 2.2.5, FAQ 4730).
     */
    l10nPtIsFinalConsumer() {
        return !this.partner_id?.vat || this.l10nPtCustomerNif() === GENERIC_NIF;
    },

    /** Digits only, or "": a partner without NIF has ``vat === false``. */
    l10nPtCustomerNif() {
        return (this.partner_id?.vat || "").replace(/\D/g, "");
    },

    /** The generic final consumer, printed only as "Consumidor final". */
    l10nPtIsGenericFinalConsumer() {
        return Boolean(
            this.partner_id &&
                (this.partner_id.id === this.config._l10n_pt_final_consumer_id ||
                    this.l10nPtCustomerNif() === GENERIC_NIF)
        );
    },

    l10nPtTaxExemptionMentions() {
        const reasons = new Set(
            this.getOrderlines()
                .map((line) => line.tax_ids)
                .flat()
                .filter((tax) => tax.l10n_pt_tax_exemption_reason)
                .map((tax) => tax.l10n_pt_tax_exemption_reason)
        );
        const exemptionReasonMap = this.session._l10n_pt_tax_exemption_reasons;
        return Array.from(reasons)
            .map((reason) => exemptionReasonMap[reason])
            .filter((label) => label)
            .sort();
    },
});
