import { Component, onPatched, proxy, signal, t, useProps, usePlugin } from "@odoo/owl";
import { CartPlugin } from "@website_sale/services/cart_plugin";
import { comboItemLineType } from "@website_sale/components/cart_lines/cart_line/cart_line";

export class OrderHistoryLine extends Component {
    static template = "website_sale.OrderHistoryLine";
    /**
     * Whether to focus the quantity input, and the data of the order line, as prepared by the
     * `_get_order_history_line_data` method of `sale.order.line`.
     *
     * Patch it to declare the data added to the order history lines by other modules.
     */
    static orderHistoryLineProps = {
        focus: t.boolean(),
        id: t.number(),
        product_id: t.number(),
        product_tmpl_id: t.number(),
        // The `unique` URL of the product's image, which the browser caches
        image_url: t.string(),
        name_short: t.string(),
        uom_name: t.string().optional(),
        product_uom_qty: t.number(),
        // The price of the product, used to compute the price of the quantity to reorder.
        combination_info_variant: t.object({ price: t.number() }),
        is_combo: t.boolean().optional(),
        combo_item_lines: t.array(comboItemLineType).optional(),
        // The combo items to add to the cart again.
        selected_combo_items: t
            .array(
                t.object({
                    id: t.number(),
                    no_variant_ptav_ids: t.array(t.number()),
                    custom_ptavs: t.array(
                        t.object({ id: t.number(), value: t.or([t.string(), t.literal(false)]) })
                    ),
                })
            )
            .optional(),
    };
    props = useProps(this.constructor.orderHistoryLineProps);
    qtyInput = signal.ref();
    cart = usePlugin(CartPlugin);

    setup() {
        this.state = proxy({ quantity: parseInt(this.props.product_uom_qty) });

        onPatched(() => {
            if (this.props.focus) {
                this.qtyInput().focus();
            }
        });
    }

    updateQuantity(value) {
        this.state.quantity = parseInt(value) || 0;
    }

    async doReorder() {
        if (this.state.quantity <= 0) {
            return;
        }

        return await this.cart.reorder({
            product_tmpl_id: this.props.product_tmpl_id,
            product_id: this.props.product_id,
            quantity: this.state.quantity,
            is_combo: this.props.is_combo,
            ...(this.props.is_combo && {
                selected_combo_items: this.props.selected_combo_items,
            }),
        });
    }
}
