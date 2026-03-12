import { Component, proxy, useProps, usePlugin, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useDebounced } from "@web/core/utils/timing";
import { CartPlugin } from "@website_sale/js/cart_plugin";

export const CLICK_DELAY = 200;

/**
 * A combo item line of a combo line, as prepared by `_prepare_combo_item_line_data`, displayed
 * with the `website_sale.CartComboItemLine` template.
 */
export const comboItemLineType = t.object({
    id: t.number(),
    name_short: t.string(),
    description_lines: t.array(t.string()),
    displayed_quantity: t.number(),
    // Only for the sellable items, which link to their product page.
    website_url: t.string().optional(),
});

export class CartLine extends Component {
    static template = "website_sale.CartLine";
    /**
     * The texts extracted from the edit mode template, and the data of the cart line, as prepared
     * by the `_prepare_cart_line_data` method of the `Cart` controller.
     *
     * Patch it to declare the data added to the cart lines by other modules.
     */
    static cartLineProps = {
        templateData: t.object(),
        // A string for the lines merged for display, e.g. the discount lines of a same reward.
        id: t.or([t.number(), t.string()]),
        product_id: t.number(),
        name_short: t.string(),
        header_name: t.string(),
        combination_name: t.string(),
        uom_name: t.string().optional(),
        description_lines: t.array(t.string()),
        // Additional pricing details, e.g. the rental price per period.
        price_info: t.string().optional(),
        // Additional details shown in the cart summary, e.g. the event slot.
        short_summary: t.array(t.string()),
        website_url: t.string(),
        // The raw image of the product, for the unsellable lines.
        image_uri: t.string().optional(),
        is_sellable: t.boolean().optional(true),
        is_combo: t.boolean().optional(false),
        combo_item_lines: t.array(comboItemLineType).optional(),
        displayed_quantity: t.number(),
        product_uom_qty: t.number(),
        min_quantity: t.number(),
        // `null` when the product isn't limited by the stock.
        max_quantity: t.or([t.number(), t.literal(null)]),
        product_minimum_quantity: t.number(),
        product_price: t.number(),
        displayed_unit_price: t.number(),
        should_show_strikethrough_price: t.boolean(),
        base_unit_price: t.number(),
        product_base_unit_price: t.number(),
        base_unit_name: t.string(),
        alert_message: t.string(),
        alert_level: t.string().optional("info"),
    };
    props = useProps(this.constructor.cartLineProps);
    cart = usePlugin(CartPlugin);

    setup() {
        this.state = proxy({
            quantity: this.props.displayed_quantity,
        });
        this.updateQuantityDebounced = useDebounced(() => {
            this.cart.updateLine(
                parseInt(this.props.id), // in case of removing consolidated discount lines, the line id can be a string
                this.props.product_id,
                this.state.quantity
            );
        }, CLICK_DELAY);
    }

    updateQuantity(quantity) {
        const newQuantity = parseInt(quantity);
        const { min_quantity, max_quantity } = this.props;

        if (
            Number.isNaN(newQuantity) ||
            newQuantity === this.state.quantity ||
            // 0 removes the line, which is always allowed.
            (min_quantity && newQuantity !== 0 && newQuantity < min_quantity) ||
            (max_quantity !== null && newQuantity > max_quantity)
        ) {
            return;
        }

        this.state.quantity = newQuantity;
        this.updateQuantityDebounced();
    }

    get minQtyMessage() {
        return _t("The minimum quantity to purchase for this product is %(min_qty)s.", {
            min_qty: this.props.product_minimum_quantity,
        });
    }

    addToWishlist() {
        this.cart.addToWishlist(this.props.id, this.props.product_id);
    }
}
