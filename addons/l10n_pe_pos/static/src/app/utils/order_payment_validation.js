import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

patch(OrderPaymentValidation.prototype, {
    isPartnerMissingId(partner) {
        return Boolean(partner && !(partner.l10n_pe_sunat_id_value ?? partner.vat));
    },
    canValidateInBackground() {
        const isMissingId =
            this.pos.isPeruvianCompany() && this.isPartnerMissingId(this.order.getPartner());
        return !isMissingId && super.canValidateInBackground(...arguments);
    },
    async isOrderValid(isForceValidate) {
        const res = await super.isOrderValid(...arguments);
        if (!this.pos.isPeruvianCompany() && res) {
            return res;
        }
        if (!res) {
            return false;
        }
        const currentPartner = this.order.getPartner();
        if (this.isPartnerMissingId(currentPartner)) {
            this.pos.editPartner(currentPartner);
            this.pos.dialog.add(AlertDialog, {
                title: _t("Missing Field"),
                body: _t("An Identification Number Is Required"),
            });
            return false;
        }
        return res;
    },
});
