import { Component, t, useProps, usePlugin } from "@odoo/owl";
import { CartPlugin } from "@website_sale/js/cart_plugin";

export class CartAccessories extends Component {
    static template = "website_sale.CartAccessories";
    props = useProps({
        templateData: t.object(),
        accessories: t.array(),
    });
    cart = usePlugin(CartPlugin);
}
