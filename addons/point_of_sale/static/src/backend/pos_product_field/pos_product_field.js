import {
    accountProductField,
    AccountProductField,
} from "@account/components/account_product_field/account_product_field";
import { registry } from "@web/core/registry";

export class PosProductField extends AccountProductField {
    static template = "point_of_sale.PosProductField";
}

export const posProductField = {
    ...accountProductField,
    component: PosProductField,
    fieldDependencies: [{ name: "attribute_description", type: "char" }],
};

registry.category("fields").add("pos_product_field", posProductField);
