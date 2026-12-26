import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { CartTotal as CartTotalComponent } from "@website_sale/js/cart_total/cart_total";
import wSaleUtils from "@website_sale/js/website_sale_utils";

export class CartTotal extends Interaction {
    static selector = "#cart_totals";
    dynamicContent = {
        _root: {
            "t-component": (el) => {
                const root = el.parentElement;
                const fromConfirmationPage = Boolean(el.dataset.fromConfirmationPage);
                const hidePromotions = Boolean(el.dataset.hidePromotions);

                const templateData = wSaleUtils.extractEditModeText(
                    root,
                    this.getTemplateDataSelectors()
                );

                return [CartTotalComponent, { templateData, hidePromotions, fromConfirmationPage }];
            },
        },
    };

    /**
     * Return the selectors of the texts to extract from the edit mode template
     * (`#cart_totals_edit_mode`), e.g. the labels customized in the website builder, and pass to
     * the `CartTotal` component as `templateData`.
     *
     * Override this method to extract the texts of the rows added by other modules.
     *
     * @returns {Object<string, string>} The CSS selectors, by `templateData` key.
     */
    getTemplateDataSelectors() {
        return {
            deliveryLabel: "#cart_totals_edit_mode .cart_delivery_label",
            untaxedLabel: "#cart_totals_edit_mode .cart_untaxed_label",
            cashRoundingLabel: "#cart_totals_edit_mode .cart_cash_rounding_label",
            totalLabel: "#cart_totals_edit_mode .cart_total_label",
            amountPaidLabel: "#cart_totals_edit_mode .cart_paid_label",
            applyPromoLabel: "#cart_totals_edit_mode .cart_apply_promo",
        };
    }
}

registry.category("public.interactions").add("website_sale.total", CartTotal);
