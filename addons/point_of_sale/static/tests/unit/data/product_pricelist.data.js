import { models } from "@web/../tests/web_test_helpers";

export class ProductPricelist extends models.ServerModel {
    _name = "product.pricelist";

    _load_pos_data_fields() {
        return ["id", "name", "display_name", "currency_id", "item_ids", "write_date"];
    }

    _records = [
        {
            id: 1,
            name: "Test Pricelist A",
            display_name: "Test Pricelist A (USD)",
            item_ids: [],
            write_date: "2025-01-01 10:00:00",
        },
        {
            id: 2,
            name: "Test Pricelist B",
            display_name: "Test Pricelist B (USD)",
            item_ids: [1],
            write_date: "2025-01-01 10:00:00",
        },
        {
            id: 3,
            name: "Test Pricelist 90%",
            display_name: "Test Pricelist 90% (USD)",
            item_ids: [2],
            write_date: "2025-01-01 10:00:00",
        },
    ];
}
