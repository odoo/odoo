import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get databaseTable() {
        return {
            ...super.databaseTable,
            "loyalty.card": {
                key: "id",
                condition: (record) =>
                    record
                        .backLink("<-pos.order.line.card_id")
                        .find((l) => !l.order_id?.canBeRemovedFromIndexedDB),
                getRecordsBasedOnLines: (orderlines) =>
                    orderlines.map((line) => line.card_id).filter((c) => c),
            },
        };
    },
    get prohibitedAutoLoadedModels() {
        return [
            ...super.prohibitedAutoLoadedModels,
            "loyalty.program",
            "loyalty.rule",
            "loyalty.reward",
        ];
    },
});
