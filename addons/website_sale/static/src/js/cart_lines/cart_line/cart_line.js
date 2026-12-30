import { Component, proxy, useProps, usePlugin, t } from "@odoo/owl";
import { CartPlugin } from "@website_sale/js/cart_plugin";

/**
 * A combo item line of a combo line, as prepared by `_get_combo_item_line_data`, displayed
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
     * by the `_get_cart_line_data` method of `sale.order.line`.
     *
     * Patch it to declare the data added to the cart lines by other modules.
     */
    static cartLineProps = {
        templateData: t.object(),
        // A string for the lines merged for display, e.g. the discount lines of a same reward.
        id: t.or([t.number(), t.string()]),
        // Only for the lines with a product.
        product_id: t.number().optional(),
        name_short: t.string(),
        header_name: t.string(),
        combination_name: t.string(),
        uom_name: t.string().optional(),
        description_lines: t.array(t.string()),
        // Additional pricing details, e.g. the rental price per period.
        pricing_description: t.string().optional(),
        // Additional details shown in the cart summary, e.g. the event slot.
        short_summary: t.array(t.string()),
        website_url: t.string().optional(),
        // The URL of the product's image, with its `unique` parameter so that the browser caches
        // it, or a placeholder for the lines without product.
        image_url: t.string(),
        // The raw data of the product's image, shown instead for the unsellable lines.
        image_uri: t.string().optional(),
        is_sellable: t.boolean().optional(true),
        is_combo: t.boolean().optional(false),
        combo_item_lines: t.array(comboItemLineType).optional(),
        displayed_quantity: t.number(),
        product_uom_qty: t.number(),
        min_quantity: t.number(),
        // `null` when the product isn't limited by the stock.
        max_quantity: t.or([t.number(), t.literal(null)]),
        product_price: t.number(),
        displayed_unit_price: t.number(),
        should_show_strikethrough_price: t.boolean(),
        base_unit_price: t.number(),
        // Only for the lines with a product.
        product_base_unit_price: t.number().optional(),
        base_unit_name: t.string().optional(),
        alert_message: t.string(),
        alert_level: t.string().optional("info"),
    };
    props = useProps(this.constructor.cartLineProps);
    cart = usePlugin(CartPlugin);

    setup() {
        this.state = proxy({
            quantity: this.props.displayed_quantity,
        });
        this.isUpdating = false;
    }

    /**
     * Update the quantity of the line right away, or remove the line with 0.
     *
     * The line is updated once at a time: the changes made meanwhile, e.g. spam clicks, are ignored.
     *
     * @param {Number|String} quantity - The new quantity, e.g. typed in the quantity input.
     * @returns {Promise<void>}
     */
    async updateQuantity(quantity) {
        const newQuantity = parseInt(quantity);
        const { min_quantity, max_quantity } = this.props;

        if (
            this.isUpdating ||
            Number.isNaN(newQuantity) ||
            newQuantity === this.state.quantity ||
            // 0 removes the line, which is always allowed.
            (min_quantity && newQuantity !== 0 && newQuantity < min_quantity) ||
            (max_quantity !== null && newQuantity > max_quantity)
        ) {
            return;
        }

        this.isUpdating = true;
        this.state.quantity = newQuantity;
        try {
            await this.cart.updateLine(
                parseInt(this.props.id), // in case of removing consolidated discount lines, the line id can be a string
                this.props.product_id,
                newQuantity
            );
        } finally {
            this.isUpdating = false;
        }
    }

    addToWishlist() {
        this.cart.addToWishlist(this.props.id, this.props.product_id);
    }
}
