import { models } from "@web/../tests/web_test_helpers";

export class BarcodeNomenclature extends models.ServerModel {
    _name = "barcode.nomenclature";

    _load_pos_data_fields() {
        return [];
    }

    _records = [
        {
            id: 1,
            name: "Default Nomenclature",
            rule_ids: [1, 2, 3, 4, 6],
            upc_ean_conv: "always",
        },
        {
            id: 2,
            name: "Default GS1 Nomenclature",
            rule_ids: [8],
            upc_ean_conv: "always",
            is_gs1_nomenclature: true,
            gs1_separator_fnc1: false,
        },
    ];
}
