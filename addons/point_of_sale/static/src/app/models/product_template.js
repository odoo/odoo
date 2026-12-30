import { registry } from "@web/core/registry";
import { markup } from "@odoo/owl";
import { ProductTemplateAccounting } from "./accounting/product_template_accounting";
import { normalize } from "@web/core/l10n/utils";

/**
 * ProductProduct, shadow of product.product in python.
 * To works properly, this model needs to be registered in the registry
 * with the key "pos_available_models". And to be instanciated with the
 * method createRelatedModels from related_models.js
 *
 * Models to load: product.product, uom.uom
 */

export class ProductTemplate extends ProductTemplateAccounting {
    static pythonModel = "product.template";
    static enableLazyGetters = false;

    setup(_vals) {
        super.setup(_vals);
        this.onUpdate();
    }

    async _onScaleNotAvailable() {}

    _skipUomSelection() {
        return this.isCombo();
    }

    getPackagingUoms(variant) {
        if (this._skipUomSelection()) {
            return [];
        }
        if (!variant && this.product_variant_ids.length === 1) {
            variant = this.product_variant_ids[0];
        }
        const packagings = new Set([...this.uom_ids, ...(variant?.extra_uom_ids || [])]);
        packagings.delete(this.uom_id);
        return packagings.size ? [this.uom_id, ...packagings] : [];
    }

    hasAttributes() {
        return this.attribute_line_ids.length > 0;
    }

    isConfigurable() {
        return this.hasAttributes() || this.getPackagingUoms().length > 0;
    }

    needToConfigure() {
        const activeLines = this.attribute_line_ids.filter((l) => l.active !== false);
        return (
            this.isCombo() ||
            (this.isConfigurable() &&
                activeLines.length > 0 &&
                activeLines.some((l) => l.attribute_id.create_variant === "no_variant"))
        );
    }

    isCombo() {
        return this.combo_ids.length;
    }

    get isScaleAvailable() {
        return true;
    }

    get parentCategories() {
        return this.cacheValues("parentCategories", () => {
            const categories = [];
            let category = this.categ_id;

            while (category) {
                categories.push(category.id);
                category = category.parent_id;
            }

            return categories;
        });
    }

    get parentPosCategIds() {
        return this.cacheValues("parentPosCategIds", () => {
            const current = [];
            const categories = this.pos_categ_ids;

            const getParent = (categ) => {
                const parentCat = categ.parent_id;
                if (parentCat) {
                    current.push(parentCat.id);
                    getParent(parentCat);
                }
            };

            for (const category of categories) {
                current.push(category.id);
                getParent(category);
            }

            return current;
        });
    }

    getImageUrl() {
        return this.image_128
            ? `/web/image?model=product.template&field=image_256&id=${this.id}&unique=${this.write_date}`
            : false;
    }

    hasDynamicAttributes() {
        return this.attribute_line_ids.some(
            (line) => line.attribute_id.create_variant === "dynamic"
        );
    }

    getVariantForCombination(attributeValues) {
        const valueIds = attributeValues
            .filter((value) => value.attribute_id.create_variant !== "no_variant")
            .map(({ id }) => id);
        if (!valueIds.length) {
            return null;
        }

        return (
            this.product_variant_ids.find((variant) => {
                // Not product_template_variant_value_ids: its domain drops values from
                // single-value attribute lines, which are part of the combination.
                const variantValueIds = variant.product_template_attribute_value_ids.map(
                    ({ id }) => id
                );
                return valueIds.every((id) => variantValueIds.includes(id));
            }) || null
        );
    }

    isDeletedCombination(attributeValues) {
        return (
            !this.hasDynamicAttributes() &&
            attributeValues.some((value) => value.attribute_id.create_variant !== "no_variant") &&
            !this.getVariantForCombination(attributeValues)
        );
    }

    _isArchivedCombination(attributeValueIds) {
        if (!this._archived_combinations) {
            return false;
        }
        const excludedPTAV = new Set();
        let isCombinationArchived = false;
        for (const archivedCombination of this._archived_combinations) {
            const ptavCommon = archivedCombination.filter((ptav) =>
                attributeValueIds.includes(ptav)
            );
            if (ptavCommon.length === attributeValueIds.length) {
                // all attributes must be disabled from each other
                archivedCombination.forEach((ptav) => excludedPTAV.add(ptav));
            } else if (ptavCommon.length === attributeValueIds.length - 1) {
                // In this case we only need to disable the remaining ptav
                const disablePTAV = archivedCombination.find(
                    (ptav) => !attributeValueIds.includes(ptav)
                );
                excludedPTAV.add(disablePTAV);
            }
            if (ptavCommon.length === attributeValueIds.length) {
                isCombinationArchived = true;
            }
        }
        this.attribute_line_ids.forEach((attribute_line) => {
            attribute_line.product_template_value_ids.forEach((ptav) => {
                ptav["excluded"] = excludedPTAV.has(ptav.id);
            });
        });
        return isCombinationArchived;
    }

    get productDescriptionMarkup() {
        return this.public_description ? markup(this.public_description) : "";
    }

    get canBeDisplayed() {
        return this.active && this.available_in_pos;
    }

    get showProductImageInSelf() {
        const config = this.models["pos.config"].getFirst();
        return config.self_ordering_mode === "kiosk" || this.image_128;
    }

    get searchString() {
        return this.cacheValues("searchString", () => {
            const fields = ["name", "default_code", "barcode"];
            const raw = fields
                .map((field) => this[field] || "")
                .filter(Boolean)
                .join(" ");

            const templateContent = normalize(raw);
            const variantContent = this.product_variant_ids.map((v) => v.searchString).join(" ");

            return variantContent ? templateContent + " " + variantContent : templateContent;
        });
    }

    get normalizedName() {
        return this.cacheValues("normalizedName", () => normalize(this.name || ""));
    }

    get displayName() {
        return this.default_code
            ? `[${this.default_code}] ${this.display_name}`
            : this.display_name;
    }

    cacheValues(key, computeFunc) {
        if (!this.cachedValues[key]) {
            this.cachedValues[key] = computeFunc();
        }
        return this.cachedValues[key];
    }

    onUpdate() {
        this.cachedValues = {};
    }

    getActiveSnooze(now) {
        return this.config.getActiveSnooze("product", { productTemplate: this, now });
    }
}
registry.category("pos_available_models").add(ProductTemplate.pythonModel, ProductTemplate);
