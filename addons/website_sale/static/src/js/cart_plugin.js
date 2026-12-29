import { Plugin } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { formatDate } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import wishlistUtils from "@website_sale/js/wishlist_utils";

/**
 * The cart state and helpers shared by the cart components, built on top of the `cart` service.
 *
 * Provided by each cart component mounted on its own (`providePlugins([CartPlugin])`), then
 * used by it and its children with `usePlugin(CartPlugin)`. The cart components only go through
 * this plugin, never through the `cart` service directly.
 */
export class CartPlugin extends Plugin {
    cartService = useService("cart");

    /**
     * The cart data shared by all the cart components, loaded with {@link loadCart}.
     *
     * See the `state` of the `cart` service.
     *
     * @returns {Object}
     */
    get state() {
        return this.cartService.state;
    }

    /**
     * Load the cart data into the shared {@link state}, unless it is already loaded.
     *
     * Call it in the `onWillStart` of the components reading the state.
     *
     * @param {Object} [options] - See the `loadCart` method of the `cart` service.
     * @returns {Promise<void>}
     */
    async loadCart(options) {
        await this.cartService.loadCart(options);
    }

    /**
     * Refresh the cart with the result of an operation made outside of the `cart` service, e.g.
     * when a discount code is applied, and notify the listeners of the `cart_amount_changed`
     * event.
     *

     * @param {Object} result - The result of the operation.
     * @param {Object} result.cart_data - The updated cart data, see `refreshCart` of the `cart`
     *      service.
     * @param {Number} result.amount - The new amount of the order.
     * @param {Number} result.minor_amount - The new amount of the order, in minor units.
     * @returns {Promise<void>}
     */
    async refreshCart(result) {
        await this.cartService.refreshCart(result.cart_data);
        this.cartService.bus.trigger("cart_amount_changed", [result.amount, result.minor_amount]);
    }

    /**
     * Fetch the accessories suggested for the cart, without its products.
     *
     * They aren't part of the cart data, so that they don't delay the cart.
     *
     * @returns {Promise<Object[]>} See the `_get_cart_accessories_data` method of `sale.order`.
     */
    async fetchAccessories() {
        return await rpc("/shop/cart/accessories");
    }

    /**
     * Fetch the order history of the customer, without the products of the cart.
     *
     * It isn't part of the cart data, as only the quick reorder needs it, once opened.
     *
     * @returns {Promise<Object>} See the `_get_order_history_data` method of `sale.order`.
     */
    async fetchOrderHistory() {
        return await rpc("/shop/cart/order_history");
    }

    /**
     * Format the given price in the currency of the cart.
     *
     * @param {Number} price
     * @returns {String}
     */
    formatPrice(price) {
        return formatCurrency(price, this.cartService.state.currency_id);
    }

    /**
     * Format the given ISO date in the user's locale.
     *
     * @param {String} date - The date, in ISO format.
     * @returns {String}
     */
    formatDate(date) {
        return formatDate(luxon.DateTime.fromISO(date));
    }

    /**
     * Update the quantity of a cart line, from the cart page.
     *
     * @param {Number} lineId - The line's id, as a `sale.order.line` id.
     * @param {Number} productId - The product's id, as a `product.product` id.
     * @param {Number} quantity - The new quantity; 0 removes the line.
     * @returns {Promise<void>}
     */
    async updateLine(lineId, productId, quantity) {
        await this.cartService.update({ lineId, productId, quantity }, { fromCartPage: true });
    }

    /**
     * Move a cart line to the wishlist.
     *
     * The product is added to the wishlist the same way as by the `AddToWishlist` interaction,
     * then the line is removed, even if the product was already in the wishlist.
     *
     * @param {Number} lineId - The line's id, as a `sale.order.line` id.
     * @param {Number} productId - The product's id, as a `product.product` id.
     * @returns {Promise<void>}
     */
    async addToWishlist(lineId, productId) {
        await wishlistUtils.addToWishlist(productId);
        await this.updateLine(lineId, productId, 0);
    }

    /**
     * Add an accessory product to the cart, from the cart page.
     *
     * @param {Object} accessory - The accessory, as prepared by the `_get_cart_accessories_data` method
     *      of `sale.order`.
     * @returns {Promise<void>}
     */
    async addAccessory(accessory) {
        await this.cartService.add(
            {
                productTemplateId: accessory.product_tmpl_id,
                productId: accessory.id,
                isCombo: accessory.type === "combo",
            },
            {
                isBuyNow: true,
                skipRedirect: true,
                hideNotification: true,
                withCartData: true,
                showQuantity: this.cartService.state.is_quantity_view_active,
            }
        );
    }

    /**
     * Add a product from the order history back to the cart.
     *
     * @param {Object} lineData
     * @param {Number} lineData.product_tmpl_id - The product template's id.
     * @param {Number} lineData.product_id - The product's id.
     * @param {Number} lineData.quantity - The quantity to add.
     * @param {Boolean} [lineData.is_combo=false] - Whether the product is a combo product.
     * @param {Object[]} [lineData.selected_combo_items] - The selected combo items, if any.
     * @returns {Promise<void>}
     */
    async reorder(lineData) {
        await this.cartService.add(
            {
                productTemplateId: lineData.product_tmpl_id,
                productId: lineData.product_id,
                isCombo: lineData.is_combo,
                quantity: lineData.quantity,
                ...(lineData.is_combo && { selected_combo_items: lineData.selected_combo_items }),
            },
            {
                isBuyNow: true,
                skipRedirect: true,
                hideNotification: true,
                skipOrderAlert: true,
                // The cart summary isn't on the page if the cart was empty.
                renderShorterCartSummary: !this.cartService.state.lines.cart_lines?.length,
                withCartData: true,
            }
        );
    }
}
