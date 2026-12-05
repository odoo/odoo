import { t, useEffect, useProps } from "@odoo/owl";
import {
    accountProductField,
    AccountProductField,
} from "@account/components/account_product_field/account_product_field";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { many2OneFieldProps } from "@web/views/fields/many2one/many2one_field";
import { Many2One, many2OneProps } from "@web/views/fields/many2one/many2one";
import { Many2XAutocomplete, many2XAutocompleteProps } from "@web/views/fields/relational_utils";
import { saleProductMixin } from "../sale_product_mixin";

export class ProductSearchMany2XAutocomplete extends Many2XAutocomplete {
    props = useProps({ ...many2XAutocompleteProps, onProductSearch: t.function().optional() });

    /**
     * @override
     */
    onInput(params) {
        this.props.onProductSearch?.(params.inputValue);
        super.onInput(params);
    }
}

export class ProductSearchMany2One extends Many2One {
    static components = {
        ...Many2One.components,
        Many2XAutocomplete: ProductSearchMany2XAutocomplete,
    };
    props = useProps({ ...many2OneProps, onProductSearch: t.function().optional() });

    /**
     * @override
     */
    get many2XAutocompleteProps() {
        return { ...super.many2XAutocompleteProps, onProductSearch: this.props.onProductSearch };
    }
}

export class SaleOrderLineProductField extends AccountProductField {
    static template = "sale.SaleProductField";
    static components = { ...AccountProductField.components, Many2One: ProductSearchMany2One };
    props = useProps({
        ...many2OneFieldProps,
        readonlyField: t.boolean().optional(),
    });

    setup() {
        super.setup();
        this.isInternalUpdate = false;
        this.wasCombo = false;
        this.lastProductSearch = "";
        let isMounted = false;

        useEffect(() => {
            const value = this.value && this.value.id;
            if (!isMounted) {
                isMounted = true;
            } else if (value && this.isInternalUpdate) {
                // we don't want to trigger product update when update comes from an external sources,
                // such as an onchange, or the product configuration dialog itself
                if (this.wasCombo) {
                    // If the previously selected product was a combo, delete its selected combo
                    // items before changing the product.
                    this.props.record.update({ selected_combo_items: "[]" });
                }
                if (this.relation === "product.template" || this.isCombo) {
                    this._onProductTemplateUpdate();
                } else {
                    this._onProductVariantUpdate();
                }
            }
            this.isInternalUpdate = false;
        });
    }

    get productName() {
        if (this.props.name == "product_template_id") {
            const product_id_data = this.props.record.data.product_id;
            if (product_id_data && product_id_data.display_name) {
                return product_id_data.display_name.split("\n")[0];
            }
        }
        return this.props.record.data[this.props.name].display_name;
    }

    get isProductClickable() {
        // product form should be accessible if the widget field is readonly
        // or if the line cannot be edited (e.g. locked SO)
        return (
            this.props.readonlyField ||
            (this.props.record.model.root.activeFields.order_line &&
                this.props.record.model.root._isReadonly("order_line"))
        );
    }

    get m2oProps() {
        const props = super.m2oProps;
        let value = props.value;
        if (this.props.readonly && this.productName) {
            value = { ...value, display_name: this.productName };
        }
        return {
            ...props,
            canOpen: this.props.canOpen && (!this.props.readonly || this.isProductClickable),
            onProductSearch: (searchTerm) => {
                this.lastProductSearch = searchTerm;
            },
            update: (value) => {
                this.isInternalUpdate = true;
                this.wasCombo = this.isCombo;
                return props.update(value);
            },
            value,
        };
    }

    get relation() {
        return this.props.record.fields[this.props.name].relation;
    }

    get value() {
        return this.props.record.data[this.props.name];
    }

    // Hooks for saleProductMixin
    get isCombo() {
        return false;
    }
    get hasConfigurationButton() {
        return false;
    }
    get isConfigurableTemplate() {
        return false;
    }
    get configurationButtonHelp() {
        return "";
    }
    _onProductTemplateUpdate() {}
    _onProductVariantUpdate() {}
    _onProductUpdate() {}
    onEditConfiguration() {}
}

// for enabling configurators and combos
patch(SaleOrderLineProductField.prototype, saleProductMixin());

export const saleOrderLineProductField = {
    ...accountProductField,
    component: SaleOrderLineProductField,
    extractProps(fieldInfo, dynamicInfo) {
        return {
            ...accountProductField.extractProps(fieldInfo, dynamicInfo),
            readonlyField: dynamicInfo.readonly,
        };
    },
    fieldDependencies: [
        { name: "is_configurable_product", type: "boolean" },
        { name: "product_type", type: "selection" },
        { name: "service_tracking", type: "selection" },
        { name: "product_template_attribute_value_ids", type: "many2many" },
    ],
};

registry.category("fields").add("sol_product_many2one", saleOrderLineProductField);
