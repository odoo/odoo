import { DataServiceOptions } from "@point_of_sale/app/models/data_service_options";
import { patch } from "@web/core/utils/patch";

patch(DataServiceOptions.prototype, {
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
                    [
                        ...orderlines.map((line) => line.card_id),
                        ...orderlines.flatMap((line) =>
                            (line.order_id?.payment_ids || []).map((p) => p.loyalty_card_id)
                        ),
                    ].filter((c) => c),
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
