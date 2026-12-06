import { Component, onWillStart, providePlugins, t, useProps, usePlugin } from "@odoo/owl";
import { CartLine } from "./cart_line/cart_line";
import { CartAccessories } from "./cart_accessories/cart_accessories";
import { CartPlugin } from "@website_sale/js/cart_plugin";

export class CartLines extends Component {
    static template = "website_sale.CartLines";
    static components = { CartLine, CartAccessories };
    props = useProps({ templateData: t.object() });

    setup() {
        providePlugins([CartPlugin]);
        this.cart = usePlugin(CartPlugin);
        onWillStart(async () => {
            await this.cart.loadCart({ withHistory: true });
        });
    }

    get data() {
        return this.cart.state.lines;
    }

    get lines() {
        return this.data.cart_lines ?? [];
    }

    get cartAccessoriesProps() {
        return {
            templateData: this.props.templateData,
            accessories: this.data.accessories,
        };
    }
}
