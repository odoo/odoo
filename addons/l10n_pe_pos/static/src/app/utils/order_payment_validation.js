import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

// Same categories as `_get_legal_entity_category_priority`, which selects the identifier sent to SUNAT
const LEGAL_ENTITY_CATEGORIES = ["EN", "VAT", "TIN", "GST", "CN"];

patch(OrderPaymentValidation.prototype, {
    async isOrderValid(isForceValidate) {
        const res = await super.isOrderValid(...arguments);
        if (!this.pos.isPeruvianCompany() && res) {
            return res;
        }
        if (!res) {
            return false;
        }
        const currentPartner = this.order.getPartner();
        if (currentPartner && !this.l10nPeIsIdentified(currentPartner)) {
            this.pos.editPartner(currentPartner);
            this.pos.dialog.add(AlertDialog, {
                title: _t("Missing Field"),
                body: _t("An Identification Number Is Required"),
            });
            return false;
        }
        return res;
    },
    l10nPeIsIdentified(partner) {
        if (partner.vat) {
            return true;
        }
        const metadata = partner.available_additional_identifiers_metadata || {};
        return Object.entries(partner.additional_identifiers || {}).some(
            ([key, value]) => value && LEGAL_ENTITY_CATEGORIES.includes(metadata[key]?.category)
        );
    },
});
