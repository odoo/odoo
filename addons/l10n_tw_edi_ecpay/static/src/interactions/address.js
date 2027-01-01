import { CustomerAddress } from "@portal/interactions/address";
import { patch } from "@web/core/utils/patch";
import { patchDynamicContent } from "@web/public/utils";

patch(CustomerAddress.prototype, {
    setup() {
        super.setup();
        patchDynamicContent(this.dynamicContent, {
            "input[name='parent_name']": { "t-on-input": this.onInputCompanyName.bind(this) },
        });
    },

    onInputCompanyName() {
        if (!this.addressForm.l10n_tw_edi_require_paper_format) {
            return;
        }
        const isCompany = Boolean(this.addressForm.parent_name.value.trim());
        if (isCompany) {
            this._hideInput("l10n_tw_edi_require_paper_format", false);
        } else {
            this._showInput("l10n_tw_edi_require_paper_format");
        }
        this._markRequired("vat", isCompany);
    },
});
