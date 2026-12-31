import { patch } from "@web/core/utils/patch";
import { PosConfig } from "@point_of_sale/../tests/unit/data/pos_config.data";

patch(PosConfig.prototype, {
    _load_pos_data_read(data) {
        data = super._load_pos_data_read(data);
        data[0]._consumidor_final_anonimo_id = 5;
        return data;
    },
});
