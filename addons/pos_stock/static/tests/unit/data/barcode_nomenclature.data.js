import { BarcodeNomenclature } from "@point_of_sale/../tests/unit/data/barcode_nomenclature.data";

BarcodeNomenclature._records = [
    ...BarcodeNomenclature._records.map((rec) => {
        if (rec.id === 1) {
            rec.rule_ids.push(7);
        }
        return rec;
    }),
    {
        id: 2,
        name: "Default GS1 Nomenclature",
        rule_ids: [101, 102, 103, 104],
        upc_ean_conv: "always",
        is_gs1_nomenclature: true,
        gs1_separator_fnc1: "(Alt029|#|\\x1D)",
    },
];
