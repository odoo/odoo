import { Dialog } from "@web/core/dialog/dialog";
import { Component, proxy, shallowEqual, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { useService } from "@web/core/utils/hooks";
import { ComboConfiguratorPopup } from "@point_of_sale/app/components/popups/combo_configurator_popup/combo_configurator_popup";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { ProductProduct } from "@point_of_sale/app/models/product_product";

export class OptionalProductPopup extends Component {
    static template = "point_of_sale.OptionalProductPopup";
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        productTemplate: t.or([t.instanceOf(ProductProduct), t.instanceOf(ProductTemplate)]),
    });

    setup() {
        this.pos = usePos();
        this.dialog = useService("dialog");
        this.state = proxy({
            product_lines:
                this.props.productTemplate?.pos_optional_product_ids.map((product) => ({
                    product_tmpl_id: product,
                    payload: [],
                    qty: 0,
                })) || [],
        });
        this.snoozeLabels = this.pos.interval.watch(
            (now) =>
                Object.fromEntries(
                    this.state.product_lines.map(({ product_tmpl_id }) => [
                        product_tmpl_id.id,
                        product_tmpl_id.getActiveSnooze(now)?.getLabel(now) || "",
                    ])
                ),
            1000,
            { equals: shallowEqual }
        );
    }

    async changeQuantity(optional_product, increase) {
        if (
            increase &&
            optional_product.qty === 0 &&
            !(await this.pos.canAddProductToCurrentOrder(optional_product.product_tmpl_id))
        ) {
            return;
        }
        if (
            optional_product.product_tmpl_id.isConfigurable() &&
            !Object.keys(optional_product.payload).length
        ) {
            const payload = await this.pos.openConfigurator(optional_product.product_tmpl_id);
            if (!payload) {
                return;
            }
            optional_product.payload = payload;
        }

        if (
            optional_product.product_tmpl_id.isCombo() &&
            !Object.keys(optional_product.payload).length
        ) {
            const payload = await makeAwaitable(this.dialog, ComboConfiguratorPopup, {
                productTemplate: optional_product.product_tmpl_id,
            });
            if (!payload) {
                return;
            }
            optional_product.payload = payload;
        }

        optional_product.qty = Math.max(0, optional_product.qty + (increase ? 1 : -1));
    }

    get buttonDisabled() {
        return this.state.product_lines.every((line) =>
            line.product_tmpl_id.uom_id.isZero(line.qty)
        );
    }

    onInputChangeQuantity(optional_product, quantity) {
        optional_product.qty = Math.max(0, parseInt(quantity) || 0);
    }

    confirm() {
        this.state.product_lines.forEach(async (product) => {
            if (product.qty > 0) {
                await this.pos.addLineToCurrentOrder(product, {});
            }
        });
        this.props.close();
    }

    cancel() {
        this.props.close();
    }
}
