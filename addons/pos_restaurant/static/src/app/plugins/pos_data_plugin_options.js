import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get databaseTable() {
        return {
            ...super.databaseTable,
            "restaurant.order.course": {
                key: "uuid",
                condition: (record) => record.order_id?.canBeRemovedFromIndexedDB,
            },
        };
    },
    get cascadeDeleteModels() {
        return [...super.cascadeDeleteModels, "restaurant.order.course"];
    },
    get dynamicModels() {
        return [...super.dynamicModels, "restaurant.order.course"];
    },
});
