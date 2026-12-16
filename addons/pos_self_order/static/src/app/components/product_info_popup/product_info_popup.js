import { Component, proxy, signal, useListener, useProps, t } from "@odoo/owl";
import { useScrollShadow } from "@pos_self_order/app/hooks/use_scroll_shadow";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { ProductProduct } from "@point_of_sale/app/models/product_product";
export class ProductInfoPopup extends Component {
    static template = "pos_self_order.ProductInfoPopup";
    props = useProps({
        productTemplate: t.or([t.instanceOf(ProductTemplate), t.instanceOf(ProductProduct)]),
        close: t.function(),
    });

    scrollContainerRef = signal.ref();

    setup() {
        this.scrollShadow = useScrollShadow(this.scrollContainerRef);
        useListener(window, "click", this.props.close);
        this.state = proxy({
            qty: 1,
        });
    }
}
