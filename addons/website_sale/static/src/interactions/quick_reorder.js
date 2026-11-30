import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { CartQuickReorder } from "@website_sale/components/cart_quick_reorder/cart_quick_reorder";
import wSaleUtils from "@website_sale/website_sale_utils";

export class QuickReorder extends Interaction {
    static selector = "#quick_reorder";
    dynamicContent = {
        _root: {
            "t-component": (el) => {
                const templateData = wSaleUtils.extractEditModeText(
                    el.parentElement,
                    this.getTemplateDataSelectors()
                );

                return [CartQuickReorder, { templateData }];
            },
        },
    };

    /**
     * Return the selectors of the texts to extract from the edit mode template
     * (`.quick_reorder_edit_mode`), e.g. the label customized in the website builder, and pass to
     * the `CartQuickReorder` component as `templateData`.
     *
     * Override this method to extract the texts of the elements added by other modules.
     *
     * @returns {Object<string, string>} The CSS selectors, by `templateData` key.
     */
    getTemplateDataSelectors() {
        return {
            quickReorderLabel: ".quick_reorder_edit_mode",
        };
    }
}

registry.category("public.interactions").add("website_sale.quick_reorder", QuickReorder);
