import { WarningDialog } from "@web/core/errors/error_dialogs";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

const LOVE_CODE_REGEX = /^([xX][0-9]{2,6}|[0-9]{3,7})$/;
const MOBILE_BARCODE_REGEX = /^\/[0-9a-zA-Z+\-.]{7}$/;

export class InvoicingInfo extends Interaction {
    static selector = "#form_l10n_tw_invoicing_info";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _submitButtons: () => document.querySelectorAll("[name='website_sale_main_button']"),
    };
    dynamicContent = {
        _submitButtons: { "t-on-click.prevent": this.locked(() => this.el.submit(), true) },
        "[name='l10n_tw_edi_is_donate']": { "t-on-change": this.onChangeDonation },
        "[name='love_code_group']": {
            "t-att-class": () => ({ "d-none": !this.isDonation }),
        },
        "[name='l10n_tw_edi_love_code']": {
            "t-on-input": this.onInputLoveCode,
            "t-att-readonly": () => this.isLoveCodeValidated,
        },
        "[name='validate_love_code']": {
            "t-on-click": this.locked(this.onClickValidateLoveCode, true),
            "t-att-disabled": () => !LOVE_CODE_REGEX.test(this.loveCode),
            "t-att-class": () => ({ "d-none": this.isLoveCodeValidated }),
        },
        "[name='reenter_love_code']": {
            "t-on-click": () => (this.isLoveCodeValidated = false),
            "t-att-class": () => ({ "d-none": !this.isLoveCodeValidated }),
        },
        "[name='carrier_group']": {
            "t-att-class": () => ({ "d-none": this.isDonation }),
        },
        "[name='l10n_tw_edi_carrier_type']": { "t-on-change": this.onChangeCarrierType },
        "[name='carrier_number_group']": {
            "t-att-class": () => ({ "d-none": !["2", "3", "4", "5"].includes(this.carrierType) }),
        },
        "[name='l10n_tw_edi_carrier_number']": {
            "t-on-input": this.onInputCarrierNumber,
            "t-att-readonly": () => this.isCarrierNumberValidated,
            "t-att-placeholder": () => this.getCarrierNumberPlaceholder(),
        },
        "[name='validate_carrier_number']": {
            "t-on-click": this.locked(this.onClickValidateCarrierNumber, true),
            "t-att-disabled": () => !MOBILE_BARCODE_REGEX.test(this.carrierNumber),
            "t-att-class": () => ({
                "d-none": this.carrierType !== "3" || this.isCarrierNumberValidated,
            }),
        },
        "[name='reenter_carrier_number']": {
            "t-on-click": () => (this.isCarrierNumberValidated = false),
            "t-att-class": () => ({ "d-none": !this.isCarrierNumberValidated }),
        },
        "[name='carrier_number_2_group']": {
            "t-att-class": () => ({ "d-none": !["4", "5"].includes(this.carrierType) }),
        },
    };

    setup() {
        this.isDonation = this.el.l10n_tw_edi_is_donate.checked;
        this.loveCode = this.el.l10n_tw_edi_love_code.value;
        this.isLoveCodeValidated = false;
        this.carrierType = this.el.l10n_tw_edi_carrier_type.value;
        this.carrierNumber = this.el.l10n_tw_edi_carrier_number.value;
        this.isCarrierNumberValidated = false;
    }

    getCarrierNumberPlaceholder() {
        switch (this.carrierType) {
            case "2":
                return _t("Example: TP03000001234567");
            case "3":
                return _t("Example: /ABCD123");
            default:
                return _t("Card hidden code");
        }
    }

    onChangeDonation(ev) {
        this.isDonation = ev.target.checked;
    }

    onInputLoveCode(ev) {
        this.loveCode = ev.target.value;
    }

    onChangeCarrierType(ev) {
        this.carrierType = ev.target.value;
        this.isCarrierNumberValidated = false;
    }

    onInputCarrierNumber(ev) {
        this.carrierNumber = ev.target.value;
    }

    async onClickValidateLoveCode() {
        this.isLoveCodeValidated = await this._checkCode(
            "/shop/l10n_tw_invoicing_info/check_love_code",
            { love_code: this.loveCode },
            _t("Love code is invalid")
        );
    }

    async onClickValidateCarrierNumber() {
        this.isCarrierNumberValidated = await this._checkCode(
            "/shop/l10n_tw_invoicing_info/check_mobile_barcode",
            { carrier_number: this.carrierNumber },
            _t("Storage Code is invalid")
        );
    }

    /**
     * Check a code with ECPay, and warn the customer if it is refused.
     */
    async _checkCode(route, params, invalidMessage) {
        try {
            const isValid = await this.waitFor(rpc(route, params));
            if (!isValid) {
                this.services.dialog.add(WarningDialog, {
                    title: _t("Error"),
                    message: invalidMessage,
                });
            }
            return isValid;
        } catch (error) {
            this.services.dialog.add(WarningDialog, {
                title: _t("ECpay Error"),
                message: error.data.message,
            });
            return false;
        }
    }
}

registry
    .category("public.interactions")
    .add("l10n_tw_edi_ecpay_website_sale.invoicing_info", InvoicingInfo);
