import { Component, useProps, t, usePlugin } from "@odoo/owl";
import { ProductProduct } from "@point_of_sale/app/models/product_product";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { IntervalPlugin } from "@point_of_sale/app/plugins/interval_plugin";
import { formatFloat } from "@web/core/utils/numbers";

export class ProductCard extends Component {
    static template = "point_of_sale.ProductCard";
    props = useProps({
        class: t.string().optional(""),
        name: t.string(),
        product: t.or([t.instanceOf(ProductTemplate), t.instanceOf(ProductProduct)]),
        productId: t.or([t.number(), t.string()]),
        comboExtraPrice: t.string().optional(),
        color: t.or([t.number(), t.literal(undefined)]).optional(),
        imageUrl: t.or([t.string(), t.boolean()]),
        onClick: t.function().optional(() => () => {}),
        showWarning: t.boolean().optional(false),
        productCartQty: t.or([t.number(), t.literal(undefined)]).optional(),
        isComboPopup: t.boolean().optional(false),
    });

    setup() {
        this.interval = usePlugin(IntervalPlugin);
        this.snoozeLabel = this.interval.watch(
            (now) => this.props.product.getActiveSnooze(now)?.getLabel(now) || "",
            1000
        );
    }

    get productQty() {
        const productUnit = this.props.product.models["decimal.precision"].find(
            (dp) => dp.name === "Product Unit"
        );
        return formatFloat(this.props.productCartQty ?? 0, {
            digits: [true, productUnit.digits],
            trailingZeros: false,
        });
    }
}
