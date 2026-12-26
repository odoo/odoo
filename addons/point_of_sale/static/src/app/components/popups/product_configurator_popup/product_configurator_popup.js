import { Dialog } from "@web/core/dialog/dialog";
import { Component, proxy, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { ProductInfoBanner } from "@point_of_sale/app/components/product_info_banner/product_info_banner";
import { ProductTemplateAttributeLine } from "@point_of_sale/app/models/product_template_attribute_line";
import { ProductTemplateAttributeValue } from "@point_of_sale/app/models/product_template_attribute_value";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { UomUom } from "@point_of_sale/app/models/uom_uom";

export const BaseProductAttributeProps = {
    attribute: t.instanceOf(ProductTemplateAttributeLine),
    selected: t.instanceOf(ProductTemplateAttributeValue),
    setSelected: t.function(),
    customValue: t.string(),
    setCustomValue: t.function(),
    allSelectedValues: t.array(t.instanceOf(ProductTemplateAttributeValue)),
    showExtraPrice: t.function(),
};

export class BaseProductAttribute extends Component {
    static template = "";

    setup() {
        super.setup(...arguments);
        this.pos = usePos();
    }

    getFormatPriceExtra(val) {
        const sign = val < 0 ? "- " : "+ ";
        return sign + this.pos.formatCurrency(Math.abs(val));
    }
}

export class RadioProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.RadioProductAttribute";
    props = useProps(BaseProductAttributeProps);
}

export class PillsProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.PillsProductAttribute";
    props = useProps(BaseProductAttributeProps);
}

export class SelectProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.SelectProductAttribute";
    props = useProps(BaseProductAttributeProps);

    onChange(event) {
        this.props.setSelected(
            this.props.attribute.values().find((value) => value.id == event.target.value)
        );
    }
}

export class ColorProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.ColorProductAttribute";
    props = useProps(BaseProductAttributeProps);
}

export class ImageProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.ImageProductAttribute";
    props = useProps(BaseProductAttributeProps);
}

export class MultiProductAttribute extends BaseProductAttribute {
    static template = "point_of_sale.MultiProductAttribute";
    props = useProps({
        ...BaseProductAttributeProps,
        selected: t.array(t.instanceOf(ProductTemplateAttributeValue)).optional(),
        customValue: t.string().optional(),
    });

    setup() {
        super.setup(...arguments);
        this.state = proxy({
            is_value_selected: this.props.attribute.values().reduce((acc, value) => {
                acc[value.id] = this.props.selected?.includes(value) || false;
                return acc;
            }, {}),
        });
    }

    onChange(value) {
        this.state.is_value_selected[value.id] = !this.state.is_value_selected[value.id];
        this.props.setSelected(
            this.props.attribute.values().filter((val) => this.state.is_value_selected[val.id])
        );
    }
}

export class UomSelection extends Component {
    static template = "point_of_sale.UomSelection";
    props = useProps({
        selectedUom: t.instanceOf(UomUom),
        availableUoMs: t.array(t.instanceOf(UomUom)),
        setSelected: t.function(),
    });
}

export class ProductConfiguratorPopup extends Component {
    static template = "point_of_sale.ProductConfiguratorPopup";
    static components = {
        RadioProductAttribute,
        ProductInfoBanner,
        PillsProductAttribute,
        SelectProductAttribute,
        ColorProductAttribute,
        ImageProductAttribute,
        MultiProductAttribute,
        UomSelection,
        Dialog,
    };
    props = useProps({
        productTemplate: t.instanceOf(ProductTemplate),
        getPayload: t.function(),
        close: t.function(),
        hideAlwaysVariants: t.boolean().optional(),
        forceVariantValue: t.array().optional(),
        line: t.instanceOf(PosOrderline).optional(),
        comboItem: t.object().optional(),
        hideUoMSelection: t.boolean().optional(false),
    });

    setup() {
        this.pos = usePos();
        this.state = proxy({
            attributes:
                this.props.line?.selectedAttributes ||
                this.attributes.reduce((acc, attribute) => {
                    acc[attribute.id] = {
                        selected: [],
                        custom_value: "",
                    };
                    return acc;
                }, {}),
            selectedUom: this.props.line?.product_uom_id || this.props.productTemplate.uom_id,
        });

        if (!this.props.line?.selectedAttributes) {
            this.initAttributes();
        }
    }

    get attributes() {
        // Archived lines are loaded along with the archived variants still using them
        return this.props.productTemplate.attribute_line_ids.filter(
            (line) => line.active !== false
        );
    }

    get selectedValues() {
        return this.attributes
            .map((attrLine) => this.state.attributes[attrLine.id]?.selected || [])
            .flat();
    }

    get product() {
        let product = null;
        const hasVariants = this.attributes.some(
            (line) => line.attribute_id.create_variant !== "no_variant"
        );

        if (hasVariants) {
            const selectedAttributeValuesIds = this.selectedValues.map(({ id }) => id);
            product = this.props.productTemplate.product_variant_ids.find(
                (product) =>
                    product.product_template_variant_value_ids?.length > 0 &&
                    product.product_template_variant_value_ids.every(({ id }) =>
                        selectedAttributeValuesIds.includes(id)
                    )
            );
        }
        return product;
    }

    initAttributes() {
        const getNext = this.generateCombinations(this.attributes);

        let combination;
        while ((combination = getNext()) !== null) {
            if (!combination.some((value) => this.pos.doHaveConflictWith(value, combination))) {
                combination.forEach((value) => {
                    const forceVariant = this.props.forceVariantValue
                        ? Object.values(this.props.forceVariantValue).find(
                              (att) => att.attribute_line_id.id == value.attribute_line_id.id
                          )
                        : false;
                    this.state.attributes[value.attribute_line_id.id].selected =
                        forceVariant || value;
                });
                break;
            }
        }
    }

    generateCombinations(attributes) {
        const values = attributes
            .filter(({ attribute_id }) => attribute_id.display_type !== "multi")
            .map((attribute) => attribute.values());
        const indices = new Array(values.length).fill(0);
        let done = false;

        return function getNextCombination() {
            if (done) {
                return null;
            }
            const combination = indices.map((idx, i) => values[i][idx]);

            for (let i = values.length - 1; i >= 0; i--) {
                if (indices[i] < values[i].length - 1) {
                    indices[i]++;
                    break;
                } else {
                    indices[i] = 0;
                    if (i === 0) {
                        done = true;
                    }
                }
            }

            return combination;
        };
    }

    setSelected(attribute) {
        return (selected) => {
            if (!this.state.attributes[attribute.id]) {
                this.state.attributes[attribute.id] = {
                    selected: {},
                    custom_value: "",
                };
            }
            this.state.attributes[attribute.id].selected = selected;
        };
    }

    setCustomValue(attribute) {
        return (custom_value) => {
            if (!this.state.attributes[attribute.id]) {
                this.state.attributes[attribute.id] = {
                    selected: {},
                    custom_value: "",
                };
            }
            this.state.attributes[attribute.id].custom_value = custom_value;
        };
    }

    computePayload() {
        return {
            attribute_value_ids: this.selectedValues.map((val) => val.id),
            attribute_custom_values: Object.values(this.state.attributes)
                .filter((attribute) => attribute.selected.is_custom)
                .reduce((acc, { selected, custom_value }) => {
                    acc[selected.id] = custom_value;
                    return acc;
                }, []),
            price_extra: this.priceExtra,
            product_uom_id: this.selectedUom.id,
        };
    }

    isArchivedCombination() {
        const selectedValuesIds = this.selectedValues
            .filter((value) => value.attribute_id.create_variant === "always")
            .map(({ id }) => id);
        return (
            selectedValuesIds.length > 0 &&
            this.props.productTemplate._isArchivedCombination(selectedValuesIds)
        );
    }

    isValidCombination() {
        return !this.selectedValues.some((value) =>
            this.pos.doHaveConflictWith(value, this.selectedValues)
        );
    }

    get title() {
        const overridedValues = {};
        const order = this.pos.getOrder();
        if (order) {
            if (order.pricelist_id) {
                overridedValues.pricelist = order.pricelist_id;
            }
            if (order.fiscal_position_id) {
                overridedValues.fiscalPosition = order.fiscal_position_id;
            }
        }

        overridedValues.priceExtra = this.priceExtra;
        // Extra price of dynamic variants not yet created
        overridedValues.priceExtra += this.selectedValues
            .filter((value) => !this.product && value.attribute_id.create_variant !== "no_variant")
            .reduce((acc, val) => acc + val.price_extra, 0);

        const product = this.product || this.props.productTemplate;
        const uom = this.selectedUom;
        if (uom.id !== this.props.productTemplate.uom_id.id) {
            overridedValues.price = this.props.productTemplate.getPrice(
                overridedValues.pricelist,
                1,
                overridedValues.priceExtra,
                false,
                this.product || this.props.productTemplate.product_variant_ids?.[0],
                false,
                [],
                uom
            );
        }
        const info = product.getTaxDetails({ overridedValues });
        const total = this.pos.formatCurrency(info?.raw_total_included_currency || 0.0);
        return `${this.props.productTemplate.display_name} | ${total}`;
    }
    get defaultCode() {
        const product = this.product || this.props.productTemplate;
        return product.default_code;
    }
    get showInfoBanner() {
        return this.props.productTemplate.is_storable;
    }
    get priceExtra() {
        return this.selectedValues
            .filter((value) => value.attribute_id.create_variant === "no_variant")
            .reduce((acc, val) => acc + val.price_extra, 0);
    }

    showExtraPrice = (value) => {
        if (!value.price_extra) {
            return false;
        }
        // Combo items add their extras on top of the combo price, always.
        if (this.props.comboItem || value.attribute_id.create_variant === "no_variant") {
            return true;
        }
        const pricelist = this.pos.getOrder()?.pricelist_id;
        const selectedIds = this.selectedValues
            .filter((val) => val.attribute_line_id.id !== value.attribute_line_id.id)
            .map(({ id }) => id);
        selectedIds.push(value.id);
        const variant = this.props.productTemplate.product_variant_ids.find(
            (product) =>
                product.product_template_variant_value_ids?.length > 0 &&
                product.product_template_variant_value_ids.every(({ id }) =>
                    selectedIds.includes(id)
                )
        );
        if (!pricelist || !variant) {
            return true;
        }
        const rule = pricelist.findBestRule(pricelist.getRulesByProductId(variant.id), 1);
        return !(rule && rule.compute_price === "fixed");
    };

    confirm() {
        this.props.getPayload(this.computePayload());
        this.props.close();
    }

    get validAttributeLineIds() {
        if (this.props.hideAlwaysVariants) {
            return this.attributes.filter((line) => line.attribute_id.create_variant !== "always");
        } else {
            return this.attributes;
        }
    }

    get availableUoMs() {
        if (this.props.hideUoMSelection) {
            return [];
        }
        return this.props.productTemplate.getPackagingUoms(this.product);
    }

    get selectedUom() {
        const uom = this.state.selectedUom;
        return this.availableUoMs.some(({ id }) => id === uom.id)
            ? uom
            : this.props.productTemplate.uom_id;
    }

    setSelectedUom(uom) {
        this.state.selectedUom = uom;
    }
}
