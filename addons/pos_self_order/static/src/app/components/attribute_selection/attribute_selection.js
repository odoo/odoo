import { Component, proxy, useProps, t, signal } from "@odoo/owl";
import { useSelfOrder } from "@pos_self_order/app/services/self_order_service";
import { AttributeSelectionHelper } from "./attribute_selection_helper";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { ProductProduct } from "@point_of_sale/app/models/product_product";

export class AttributeSelection extends Component {
    static template = "pos_self_order.AttributeSelection";
    props = useProps({
        productTemplate: t.or([t.instanceOf(ProductTemplate), t.instanceOf(ProductProduct)]),
        onSelection: t.function().optional(),
        isCombo: t.boolean().optional(),
    });

    customValueInputRef = signal.ref();

    setup() {
        this.selfOrder = useSelfOrder();
        this.envSelectedValues = proxy(this.env.selectedValues);
        this.attributesToDisplay = this.props.productTemplate.attribute_line_ids.filter(
            (a) => this.availableAttributeValue(a).length > 0
        );
    }

    get selectedValues() {
        return (this.envSelectedValues[this.props.productTemplate.id] ??=
            new AttributeSelectionHelper(this.selfOrder, this.attributesToDisplay));
    }

    isValueSelected(attribute, value) {
        return this.selectedValues.isValueSelected(attribute, value);
    }

    selectAttribute(attribute, value) {
        this.selectedValues.selectAttribute(attribute, value, (singleSelection, ...args) => {
            this.props.onSelection?.(singleSelection, ...args);
            if (!singleSelection || value.is_custom) {
                return;
            }
            const nextAttribute = this.selectedValues.getMissingAttributeValue(
                this.attributesToDisplay
            );
            if (nextAttribute) {
                document
                    .getElementById(nextAttribute.attribute_id.id)
                    ?.scrollIntoView({ behavior: "smooth" });
            } else {
                const scrollContainerEl = document.getElementById("o-self-scroll-container");
                scrollContainerEl?.scrollTo({
                    top: scrollContainerEl.scrollHeight,
                    behavior: "smooth",
                });
            }
        });
    }

    availableAttributeValue(attribute) {
        const isKiosk = this.selfOrder.kioskMode;
        const isNoVariantCreation = attribute.attribute_id.create_variant === "no_variant";
        return attribute.product_template_value_ids.filter((a) => {
            if (isKiosk && a.is_custom) {
                return false;
            }
            if (this.props.isCombo) {
                return isNoVariantCreation;
            }
            return true;
        });
    }

    getCustomSelectedValue(attribute) {
        if (attribute.attribute_id.display_type === "multi") {
            return null;
        }
        const valueId = this.selectedValues.getSelectedValue(attribute);
        if (!valueId) {
            return null;
        }

        const value = this.selfOrder.models["product.template.attribute.value"].get(valueId);
        if (value?.is_custom) {
            return value;
        }

        return null;
    }
    /*
    // TODO: Initialize attributes required for editing a line item
    initAttribute() {

        const initCustomValue = (value) => {
            const selectedValue = this.selfOrder.editedLine?.custom_attribute_value_ids.find(
                (v) => v.custom_product_template_attribute_value_id === value.id
            );

            return {
                custom_product_template_attribute_value_id: this.selfOrder.models[
                    "product.template.attribute.value"
                ].get(value.id),
                custom_value: selectedValue || "",
            };
        };

        const initValue = (value) => {
            if (this.selfOrder.editedLine?.attribute_value_ids.includes(value.id)) {
                return value.id;
            }
            return false;
        };

        for (const attr of this.props.productTemplate.attribute_line_ids) {
            this.selectedValues[attr.id] = {};

            for (const value of attr.product_template_value_ids) {
                if (attr.attribute_id.display_type === "multi") {
                    this.selectedValues[attr.id][value.id] = initValue(value);
                } else if (typeof this.selectedValues[attr.id] !== "number") {
                    this.selectedValues[attr.id] = initValue(value);
                }

                if (value.is_custom) {
                    this.env.customValues[value.id] = initCustomValue(value);
                }
            }
        }
    }*/

    shouldShowPriceExtra(value) {
        const priceExtra = value.price_extra;
        return !this.selfOrder.config.currency_id.isZero(priceExtra);
    }

    formatExtraPrice(value) {
        const priceExtra = value.price_extra;
        const sign = priceExtra < 0 ? "- " : "+ ";
        return sign + this.selfOrder.formatMonetary(Math.abs(priceExtra));
    }
}
