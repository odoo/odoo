import { models } from "@web/../tests/web_test_helpers";

export class BarcodeRule extends models.ServerModel {
    _name = "barcode.rule";

    _load_pos_data_fields() {
        return [];
    }

    _records = [
        {
            id: 1,
            name: "Product Barcodes",
            barcode_nomenclature_id: 1,
            sequence: 90,
            type: "product",
            encoding: "any",
            pattern: ".*",
            alias: "",
        },
        {
            id: 2,
            name: "Customer Barcodes",
            barcode_nomenclature_id: 1,
            sequence: 40,
            type: "client",
            encoding: "any",
            pattern: "042",
            alias: "",
        },
        {
            id: 3,
            name: "Discount Barcodes",
            barcode_nomenclature_id: 1,
            sequence: 20,
            type: "discount",
            encoding: "any",
            pattern: "22{NN}",
            alias: "",
        },
        {
            id: 4,
            name: "Cashier Barcodes",
            barcode_nomenclature_id: 1,
            sequence: 50,
            type: "cashier",
            encoding: "any",
            pattern: "041",
            alias: "",
        },
        // Record 5 in pos_loyalty
        {
            id: 6,
            name: "Price Barcodes",
            barcode_nomenclature_id: 1,
            sequence: 10,
            type: "price",
            encoding: "ean13",
            pattern: "23.....{NNNDD}",
            alias: "",
        },
        {
            id: 7,
            name: "Order QR Codes",
            barcode_nomenclature_id: 1,
            sequence: 10,
            type: "order",
            encoding: "any",
            pattern: String.raw`https?://[^/?#]+/(pos/ticket)?\?order_uuid=[\w-]+&oscan_order=true$`,
            alias: "",
        },
        {
            id: 8,
            name: "Global Trade Item Number (GTIN)",
            barcode_nomenclature_id: 2,
            sequence: 101,
            type: "product",
            encoding: "gs1-128",
            pattern: "(01)(\\d{14})",
            alias: "",
            gs1_content_type: "identifier",
        },
    ];
}
