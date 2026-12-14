import { registry } from "@web/core/registry";
import {
    ListTextField,
    listTextField,
    TextField,
    textField,
} from "@web/views/fields/text/text_field";

/**
 * Posted lines store the product name as the first line of their description, so the entry keeps
 * it even if the product is renamed. Hide it, as the product is displayed next to the description.
 * The first line of the label is the product name in the language it was stored with.
 */
function getDescription(record, description) {
    const { label, product_id } = record.data;
    if (!product_id || !label || !description) {
        return description;
    }
    const productName = label.split("\n", 1)[0];
    const [firstLine, ...otherLines] = description.split("\n");
    return firstLine === productName ? otherLines.join("\n") : description;
}

export class AccountDescriptionTextField extends TextField {
    get value() {
        return getDescription(this.props.record, super.value);
    }
}

export class ListAccountDescriptionTextField extends ListTextField {
    get value() {
        return getDescription(this.props.record, super.value);
    }
}

const fieldDependencies = [{ name: "label", type: "text" }];

registry.category("fields").add("account_description_text", {
    ...textField,
    component: AccountDescriptionTextField,
    fieldDependencies,
});

registry.category("fields").add("list.account_description_text", {
    ...listTextField,
    component: ListAccountDescriptionTextField,
    fieldDependencies,
});
