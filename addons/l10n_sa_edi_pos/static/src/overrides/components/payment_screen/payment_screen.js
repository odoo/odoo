<<<<<<< 089ea3e3188ca030945a33043bb1f94867ff88dd
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { markup } from "@odoo/owl";

patch(PaymentScreen.prototype, {
    //@Override
    shouldDownloadInvoice() {
        // For SA companies the PDF is deferred (generated on demand). Skip the
        // automatic post-checkout download so the cashier is never presented
        // with a proforma instead of the real invoice.
        if (this.currentOrder?.isSACompany) {
            return false;
        }
        return super.shouldDownloadInvoice();
    },
    async validateOrder(_isForceValidate) {
        const order = this.currentOrder;
        if (order.isInvoiceMandatoryForSA) {
            order.set_to_invoice(true);
        }
        return super.validateOrder(...arguments);
    },
    //@Override
    async _finalizeValidation() {
        await super._finalizeValidation(...arguments);
        const order = this.currentOrder;
        // note: isSACompany guarantees order.is_to_invoice()
        // note: Skips entirely if journal is not onboarded or electronic invoicing is not selected
        // Also skip if invoice is not mandatory(Ex: settlement)
        if (
            order.isSACompany &&
            order.finalized &&
            !order.l10n_sa_invoice_qr_code_str &&
            order.isInvoiceMandatoryForSA
        ) {
            const orderError = _t("%s by going to Backend > Orders > Invoice", order.pos_reference);
            const href = `/odoo/customer-invoices/${this.currentOrder?.raw?.account_move}`;
            const link = markup(
                `<a target="_blank" href=${href} class="text-info fw-bolder">${_t("Invoice")}</a>`
            );
            const errorInfo = this.currentOrder.raw.account_move ? link : orderError;
            const message = _t(
                `The Receipt and Invoice generated here are not valid documents as there is ` +
                    `an error in their processing. You need to resolve the errors first in %s` +
                    `. Upon Successful submission, you can reprint the Invoice and the Receipt.`,
                errorInfo
            );

            this.dialog.add(ConfirmationDialog, {
                title: _t("ZATCA Validation Error"),
                body: message,
            });
        }
    },
});
||||||| 3aea9b0f8463621fef5543c437c96de0abe5edf4
=======
/** @odoo-module */

import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { ZatcaErrorPopup } from "@l10n_sa_edi_pos/app/zatca_error_popup/zatca_error_popup";
import { _t } from "@web/core/l10n/translation";
import { sprintf } from "@web/core/utils/strings";
import { patch } from "@web/core/utils/patch";
import { htmlEscape, markup } from "@odoo/owl";

patch(PaymentScreen.prototype, {
    //@Override
    shouldDownloadInvoice() {
        // For SA companies the PDF is deferred (generated on demand). Skip the
        // automatic post-checkout download so the cashier is never presented
        // with a proforma instead of the real invoice.
        if (this.pos.isSACompany) {
            return false;
        }
        return super.shouldDownloadInvoice();
    },
    //@Override
    async _finalizeValidation() {
        await super._finalizeValidation(...arguments);
        const order = this.currentOrder;
        if (
            this.pos.isSACompany &&
            order.finalized &&
            !order.l10n_sa_invoice_qr_code_str &&
            order.isInvoiceMandatoryForSA
        ) {
            const orderError = _t("%s by going to Backend > Orders > Invoice", order.name);
            const href = `/web#model=account.move&id=${order.account_move}&view_type=form`;
            const link = markup`<a target="_blank" href="${href}" class="text-info fw-bolder">${_t("Invoice")}</a>`;
            const errorInfo = order.account_move ? link : orderError;
            // Escape the translation before inserting the link into it.
            const message = markup(
                sprintf(
                    htmlEscape(
                        _t(
                            "The Receipt and Invoice generated here are not valid documents as there is an error in their processing. You need to resolve the errors first in %s. Upon Successful submission, you can reprint the Invoice and the Receipt."
                        )
                    ),
                    htmlEscape(errorInfo)
                )
            );

            this.popup.add(ZatcaErrorPopup, { body: message });
        }
    },
});
>>>>>>> ddc4d93dc4cdff2ff4b7c753302cb1ccef9de17d
