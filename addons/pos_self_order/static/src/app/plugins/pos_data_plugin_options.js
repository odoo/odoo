import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get databaseTable() {
        return {
            "pos.order": {
                key: "uuid",
                condition: (record) => false,
            },
            "pos.order.line": {
                key: "uuid",
                condition: (record) => false,
            },
            "pos.payment": {
                key: "uuid",
                condition: (record) => false,
            },
            "pos.payment.method": {
                key: "id",
                condition: (record) => false,
            },
        };
    },
});
