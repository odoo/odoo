import { PosDataPluginOptions } from "@point_of_sale/app/plugins/pos_data_plugin_options";
import { patch } from "@web/core/utils/patch";

patch(PosDataPluginOptions.prototype, {
    get uniqueModels() {
        return [...super.uniqueModels, "hr.employee"];
    },
});
