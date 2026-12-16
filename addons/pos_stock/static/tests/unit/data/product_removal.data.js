import { models } from "@web/../tests/web_test_helpers";

export class ProductRemoval extends models.ServerModel {
    _name = "product.removal";

    _load_pos_data_fields() {
        return ["method"];
    }

    _records = [
        { id: 1, method: "fifo", write_date: "2025-01-01 10:00:00" },
        { id: 2, method: "lifo", write_date: "2025-01-01 10:00:00" },
    ];
}
