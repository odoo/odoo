import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get databaseTable() {
        return {
            ...super.databaseTable,
            "event.registration": {
                key: "uuid",
                condition: (record) =>
                    !record.pos_order_line_id ||
                    record.pos_order_line_id?.order_id?.canBeRemovedFromIndexedDB,
            },
            "event.registration.answer": {
                key: "uuid",
                condition: (record) =>
                    !record.registration_id ||
                    record.registration_id?.pos_order_line_id?.order_id?.canBeRemovedFromIndexedDB,
            },
        };
    },
    get dynamicModels() {
        return [...super.dynamicModels, "event.registration", "event.registration.answer"];
    },
    get prohibitedAutoLoadedModels() {
        return [...super.prohibitedAutoLoadedModels, "event.registration"];
    },
});
