import { patch } from "@web/core/utils/patch";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { BomOverviewControlPanel } from "@mrp/components/bom_overview_control_panel/mrp_bom_overview_control_panel";

patch(BomOverviewControlPanel.prototype, {
    async buyFromBoM() {
        return this.action.doAction({
            res_model: "purchase.order",
            type: "ir.actions.act_window",
            views: [[false, "form"]],
            context: {
                default_partner_id: this.props.data.vendor_id,
                default_order_line: [
                    x2ManyCommands.create(false, {
                        product_id: this.props.data.product_id,
                        product_qty: this.props.bomQuantity,
                        uom_id: this.props.data.bom_uom_id,
                    }),
                ],
            },
        });
    },
});
