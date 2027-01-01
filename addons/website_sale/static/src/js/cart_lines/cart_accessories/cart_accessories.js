import { Component, proxy, t, useOnChange, useProps, usePlugin } from "@odoo/owl";
import { KeepLast } from "@web/core/utils/concurrency";
import { CartPlugin } from "@website_sale/js/cart_plugin";

export class CartAccessories extends Component {
    static template = "website_sale.CartAccessories";
    props = useProps({ templateData: t.object() });
    cart = usePlugin(CartPlugin);

    setup() {
        this.state = proxy({ accessories: [] });
        this.keepLast = new KeepLast();
        // Loaded without delaying the cart, then again when its products change, as the
        // accessories leave them out, or its pricelist, as it sets their prices
        useOnChange(
            () => [
                this.cart.state.lines.pricelist_id,
                ...(this.cart.state.lines.product_ids ?? []),
            ],
            () => {
                this.loadAccessories();
            }
        );
    }

    async loadAccessories() {
        this.state.accessories = await this.keepLast.add(this.cart.fetchAccessories());
    }
}
