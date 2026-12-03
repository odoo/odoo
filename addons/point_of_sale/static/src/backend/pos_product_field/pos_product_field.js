import {
    accountProductField,
    AccountProductField,
} from "@account/components/account_product_field/account_product_field";
import { registry } from "@web/core/registry";

export class PosProductField extends AccountProductField {
    static template = "point_of_sale.PosProductField";

    get attributeDescription() {
        const { attribute_value_ids, custom_attribute_value_ids, product_id } =
            this.props.record.data;
        const variantValueIds = product_id?.product_template_variant_value_ids || [];
        const customValueNames = Object.fromEntries(
            custom_attribute_value_ids.records.map(({ data }) => [
                data.custom_product_template_attribute_value_id.id,
                data.name,
            ])
        );
        const attributeNames = attribute_value_ids.records
            .filter(({ resId }) => resId in customValueNames || !variantValueIds.includes(resId))
            .map(({ resId, data }) => customValueNames[resId] || data.name);
        return attributeNames.length ? `(${attributeNames.join(", ")})` : "";
    }
}

export const posProductField = {
    ...accountProductField,
    component: PosProductField,
    // Declared so the hidden columns holding them still load their sub-fields.
    fieldDependencies: [
        { name: "attribute_value_ids", type: "many2many" },
        { name: "custom_attribute_value_ids", type: "one2many" },
    ],
    relatedFields: [{ name: "product_template_variant_value_ids", type: "many2many" }],
};

registry.category("fields").add("pos_product_field", posProductField);
