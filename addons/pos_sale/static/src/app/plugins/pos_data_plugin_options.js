import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get databaseTable() {
        return {
            ...super.databaseTable,
            "sale.order": {
                key: "id",
                condition: (record) =>
                    record.models["pos.order.line"].find(
                        (l) => l.sale_order_origin_id?.id === record.id
                    ),
                getRecordsBasedOnLines: (orderlines) =>
                    orderlines.map((line) => line.sale_order_origin_id).filter((so) => so),
            },
            "sale.order.line": {
                key: "id",
                condition: (record) =>
                    record.models["pos.order.line"].find(
                        (l) => l.sale_order_line_id?.id === record.id
                    ),
                getRecordsBasedOnLines: (orderlines) =>
                    orderlines.map((line) => line.sale_order_line_id).filter((sol) => sol),
            },
        };
    },
});
