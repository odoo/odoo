import { patch } from "@web/core/utils/patch";
import { ProductCategory } from "@point_of_sale/../tests/unit/data/product_category.data";

patch(ProductCategory.prototype, {
    _load_pos_data_fields() {
        return [...super._load_pos_data_fields(), "removal_strategy_id"];
    },
});
