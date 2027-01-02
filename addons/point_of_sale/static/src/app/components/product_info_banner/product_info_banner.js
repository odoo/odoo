import { Component, onWillDestroy, proxy, useOnChange, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";
import { AccordionItem } from "@point_of_sale/app/components/accordion_item/accordion_item";
import { debounce } from "@web/core/utils/timing";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { ProductProduct } from "@point_of_sale/app/models/product_product";

export class ProductInfoBanner extends Component {
    static template = "point_of_sale.ProductInfoBanner";
    static components = {
        AccordionItem,
    };
    props = useProps({
        productTemplate: t.instanceOf(ProductTemplate),
        product: t.or([t.instanceOf(ProductProduct), t.literal(null)]).optional(),
        info: t.object().optional(),
    });

    setup() {
        this.pos = usePos();
        this.fetchStock = useTrackedAsync((pt, p) => this.pos.getProductInfo(pt, 1, 0, p), {
            keepLast: true,
        });
        this.ui = this.pos.ui;
        this.state = proxy({
            other_warehouses: [],
            available_quantity: 0,
            free_qty: 0,
            uom: "",
        });
        const debouncedFetchStocks = debounce(async (product, productTemplate) => {
            let result = {};
            if (!this.props.info) {
                await this.fetchStock.call(productTemplate, product);
                if (this.fetchStock.status === "error") {
                    throw this.fetchStock.result;
                }
                result = this.fetchStock.result;
            } else {
                result = this.props.info;
            }

            if (result) {
                this.updateState(result.productInfo);
            }
        }, 500);

        useOnChange(
            () => [this.props.product],
            (product) => {
                if (this.props.productTemplate) {
                    debouncedFetchStocks(product, this.props.productTemplate);
                }
            }
        );
        onWillDestroy(() => debouncedFetchStocks.cancel());
    }

    updateState(productInfo) {
        this.state.free_qty = productInfo.free_qty;
        this.state.uom = productInfo.uom;
    }
}
