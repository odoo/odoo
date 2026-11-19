import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { CartQuickReorder } from "@website_sale/js/cart_quick_reorder/cart_quick_reorder";
import wSaleUtils from "@website_sale/js/website_sale_utils";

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

    /**
     * Update the total price display for the related line.
     *
     * @private
     * @param {Element} qtyInput - The quantity input element.
     * @param {number} qty - The quantity.
     * @param {number} priceUnit - The unit price.
     * @param {number} digits - The number of decimal digits for the currency.
     * @return {void}
     */
    _updateTotalPrice(qtyInput, qty, priceUnit, digits) {
        const priceEl = qtyInput.closest('.o_wsale_quick_reorder_line').querySelector(
            '.o_wsale_quick_reorder_product_price .oe_currency_value'
        );
        if (priceEl) {
            const totalPrice = (qty * priceUnit).toFixed(digits);
            priceEl.textContent = totalPrice;
        }
    }

    /**
     * Trigger the reorder action when Enter key is pressed on quantity input.
     *
     * @param {Event} ev
     * @return {void}
     */
    async triggerReorderOnEnter(ev) {
        if (ev.key !== 'Enter') return;

        const addButton = ev.currentTarget.closest('.o_wsale_quick_reorder_line').querySelector(
            '.o_wsale_quick_reorder_product_button'
        );
        if (addButton && !addButton.classList.contains('disabled')) {
            addButton.click();
        }
    }

    /**
     * Reorder the product and update the page's content.
     *
     * @param {Event} ev
     * @return {void}
     */
    async reorderProduct(ev) {
        // Extract product data from the button dataset.
        const addButtonDataset = ev.currentTarget.dataset;
        const productTemplateId = parseInt(addButtonDataset.productTemplateId, 10);
        const productId = parseInt(addButtonDataset.productId, 10);
        let quantity = parseInt(addButtonDataset.quantity);
        const isCombo = addButtonDataset.productType === 'combo';
        const selectedComboItems = JSON.parse(addButtonDataset.selectedComboItems || '[]');

        // Capture the button index before DOM updates.
        const allButtons = document.querySelectorAll('.o_wsale_quick_reorder_product_button');
        const currentButtonIndex = Array.from(allButtons).indexOf(ev.currentTarget);

        // Process combo products if applicable.
        let linkedProducts = [];
        if (isCombo) {
            const { quantity: updatedQty, combos } = await rpc(
                '/website_sale/combo_configurator/get_data',
                {
                    product_tmpl_id: productTemplateId,
                    quantity: quantity,
                    date: serializeDateTime(luxon.DateTime.now()),
                    selected_combo_items: selectedComboItems,
                }
            );
            quantity = updatedQty;
            linkedProducts = combos
                .flatMap(combo => new ProductCombo(combo).selectedComboItems)
                .map(comboItem => ({
                    product_template_id: comboItem.product.product_tmpl_id,
                    parent_product_template_id: productTemplateId,
                    quantity: quantity,
                    ...serializeComboItem(comboItem),
                }));
        }

        const data = await this.waitFor(rpc('/shop/cart/quick_add', {
            product_template_id: productTemplateId,
            product_id: productId,
            quantity: quantity,
            ...(isCombo && { linked_products: linkedProducts }),
        }));

        if (data.tracking_info?.length) {
            wSaleUtils.dispatchTrackingEvent("add_to_cart_event", {
                currency: data.currency,
                items: data.tracking_info,
            });
        }

        data['website_sale.shorter_cart_summary'] = markup(
            data['website_sale.shorter_cart_summary']
        );
        data['website_sale.cart_lines'] = markup(data['website_sale.cart_lines']);
        data['website_sale.total'] = markup(data['website_sale.total']);
        data['website_sale.quick_reorder_history'] = markup(
            data['website_sale.quick_reorder_history']
        );

        // Add the product to the cart and update the DOM.
        const cart = this.el.closest('#shop_cart');
        const cartSummary = document.querySelector('.o_wsale_shorter_cart_summary');
        // `updateCartNavBar` regenerates the cart lines and `updateQuickReorderSidebar` regenerates
        // the quick reorder products, so we need to stop and start interactions to make sure the
        // regenerated cart lines and reorder products are properly handled.
        this.services['public.interactions'].stopInteractions(cart);
        this.services['public.interactions'].stopInteractions(cartSummary);
        wSaleUtils.updateCartNavBar(data);
        wSaleUtils.updateQuickReorderSidebar(data);
        this.services['public.interactions'].startInteractions(cart);
        this.services['public.interactions'].startInteractions(cartSummary);
        for (const notification of data.notifications) {
            if (notification.type === 'warning') {
                this.services.cart.showWarning(notification.data.warning_message);
            }
        }

        // Move the focus to the next quantity input.
        this._focusNextQuantityInput(currentButtonIndex);
    }

    /**
     * Moves the focus to the next quantity input.
     *
     * @param {HTMLElement} buttonIndex - The index of the reorder button that was clicked before
     *                                    DOM updates.
     * @return {void}
     */
    _focusNextQuantityInput(buttonIndex) {
        const allQuantityInputs = document.querySelectorAll('.o_wsale_quick_reorder_qty_input');
        const nextInput = allQuantityInputs[buttonIndex];
        if (nextInput) {
            nextInput.focus();
            nextInput.select();
        }
    }

}

registry.category("public.interactions").add("website_sale.quick_reorder", QuickReorder);
