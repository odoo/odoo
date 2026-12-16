import { models } from "@web/../tests/web_test_helpers";
import { isIterable } from "@web/core/utils/arrays";

const { DateTime } = luxon;

export class ProductAttributeCustomValue extends models.ServerModel {
    _name = "product.attribute.custom.value";

    create() {
        const customValue = super.create(...arguments);
        this.write(isIterable(customValue) ? customValue : [customValue], {
            write_date: DateTime.now().toFormat("yyyy-MM-dd HH:mm:ss"),
        });
        return customValue;
    }

    _load_pos_data_fields() {
        return [
            "custom_value",
            "custom_product_template_attribute_value_id",
            "pos_order_line_id",
            "write_date",
            "uuid",
        ];
    }

    _load_pos_data_dependencies() {
        return ["pos.order.line"];
    }
}
