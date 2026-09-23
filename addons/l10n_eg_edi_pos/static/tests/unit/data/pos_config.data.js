import { patch } from "@web/core/utils/patch";
import { PosConfig } from "@point_of_sale/../tests/unit/data/pos_config.data";

patch(PosConfig.prototype, {
    _load_pos_data_read(data) {
        data = super._load_pos_data_read(data);
        data[0]._l10n_eg_edi_invoicing_threshold = 500;
        return data;
    },
});

PosConfig._records = PosConfig._records.map((record) => ({
    ...record,
    company_id: 255,
    l10n_eg_edi_pos_enable: true,
}));
