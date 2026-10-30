import { Component, useProps, types as t } from "@odoo/owl";
import { reportExtensionRegistry, SLOT_LINE_NAME, usePosReport } from "../pos_report_plugin";

export class SaleDetailsLineExtension extends Component {
    static template = "point_of_sale.SaleDetailsExtension";
    props = useProps({
        line: t.object(),
        depth: t.number().optional(0),
    });

    setup() {
        this.report = usePosReport();
    }
}

reportExtensionRegistry.add(
    "sales_detail.line",
    {
        handler: "pos.sales.detail.report",
        slot: SLOT_LINE_NAME,
        component: SaleDetailsLineExtension,
    },
    { sequence: 10 }
);
