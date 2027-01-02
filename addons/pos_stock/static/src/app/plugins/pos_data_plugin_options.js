import { patch } from "@web/core/utils/patch";
import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";

patch(PosDataPluginOptions.prototype, {
    get dynamicModels() {
        return ["pos.pack.operation.lot", ...super.dynamicModels];
    },

    get cascadeDeleteModels() {
        return ["pos.pack.operation.lot", ...super.cascadeDeleteModels];
    },
});
