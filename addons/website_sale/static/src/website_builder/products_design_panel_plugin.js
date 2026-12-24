import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { ProductsDesignPanel } from "./products_design_panel";

const ROUNDNESS_CLASS_PREFIX = "o_wsale_products_opt_rounded_";

export class ProductsDesignPanelPlugin extends Plugin {
    static id = "productsDesignPanel";
    static dependencies = ["builderActions", "builderComponents"];

    resources = {
        builder_actions: {
            classActionWithSave: ClassActionWithSuggestedAction,
            setGap: SetGapAction,
        },
        builder_components: {
            ProductsDesignPanel,
        },
        on_ready_to_save_document_handlers: this.onSave.bind(this),
        dirty_trackers: {
            selector: "#o_wsale_products_grid",
            dirtyClass: "o_dirty_product_design_list",
            match: "self",
        },
        product_design_list_to_save: {
            selector: "#o_wsale_products_grid",
            getData(el) {
                const productOptClasses = Array.from(el.classList).filter((className) =>
                    className.startsWith("o_wsale_products_opt_")
                );
                const updateData = {
                    shop_opt_products_design_classes: productOptClasses.join(" "),
                };

                updateData.shop_gap = el.style.getPropertyValue("--o-wsale-products-grid-gap");
                updateData.shop_opt_products_image_bg =
                    el.style.getPropertyValue("--wsale-product-thumb-bg") || false;
                return updateData;
            },
        },
    };

    setup() {
        this.productDesignListToSave = this.getResource("product_design_list_to_save");
    }

    async onSave() {
        const dirtyProductDesignListEls = Array.from(
            this.editable.querySelectorAll(".o_dirty_product_design_list")
        );
        for (const el of dirtyProductDesignListEls) {
            const updateData = {};
            for (const { selector, getData } of this.productDesignListToSave) {
                if (!el.matches(selector)) {
                    continue;
                }
                Object.assign(updateData, getData(el));
            }

            // Save data
            if (Object.keys(updateData).length > 0) {
                await rpc("/shop/config/website", updateData);
            }
            el.classList.remove("o_dirty_product_design_list");
        }
    }
}

/**
 * Handles suggestedClasses with clean slate approach and delegates to classAction/setClassRange
 */
export class ClassActionWithSuggestedAction extends BuilderAction {
    static id = "classActionWithSave";
    static dependencies = ["builderActions"];

    setup() {
        this.classAction = this.dependencies.builderActions.getAction('classAction');
        this.setClassRangeAction = this.dependencies.builderActions.getAction('setClassRange');
    }

    getPriority(context) {
        const targetAction = Array.isArray(context.params.className) ?
            this.setClassRangeAction : this.classAction;
        return targetAction.getPriority?.(context) || 0;
    }

    /**
     * The wishlist follows the roundness of the shop: ignore the one of the presets there.
     */
    getPresetParams({ editingElement, params: { className, suggestedClasses } }) {
        if (!editingElement.matches(".o_wishlist_table")) {
            return { className, suggestedClasses };
        }
        const withoutRoundness = (classes) =>
            typeof classes === "string"
                ? classes
                    .split(/\s+/)
                    .filter((cls) => !cls.startsWith(ROUNDNESS_CLASS_PREFIX))
                    .join(" ")
                : classes;
        return {
            className: withoutRoundness(className),
            suggestedClasses: withoutRoundness(suggestedClasses),
        };
    }

    isApplied(context) {
        // Transform parameters to match expected format
        const { className } = this.getPresetParams(context);

        const targetAction = Array.isArray(className) ?
            this.setClassRangeAction : this.classAction;

        // Transform context to match what the target action expects
        const delegatedContext = {
            ...context,
            params: { mainParam: className }
        };

        return targetAction.isApplied(delegatedContext);
    }

    getValue(context) {
        const { className } = this.getPresetParams(context);
        const targetAction = Array.isArray(className) ?
            this.setClassRangeAction : this.classAction;

        const delegatedContext = {
            ...context,
            params: { mainParam: className }
        };

        return targetAction.getValue?.(delegatedContext);
    }

    apply(context) {
        const { editingElement } = context;
        const { className, suggestedClasses } = this.getPresetParams(context);

        if (suggestedClasses) {
            this.applySuggestedClasses(editingElement, suggestedClasses);
        }

        // Delegate DOM manipulation to appropriate action
        const targetAction = Array.isArray(className) ? this.setClassRangeAction : this.classAction;

        const delegatedContext = {
            ...context,
            params: { mainParam: className }
        };

        return targetAction.apply(delegatedContext);
    }

    clean(context) {
        const { editingElement } = context;
        const { className, suggestedClasses } = this.getPresetParams(context);

        if (suggestedClasses) {
            this.cleanSuggestedClasses(editingElement, suggestedClasses);
        }

        // Delegate DOM manipulation to appropriate action
        const targetAction = Array.isArray(className) ? this.setClassRangeAction : this.classAction;

        return targetAction.clean({
            ...context,
            params: { mainParam: className }
        });
    }

    /**
     * Clean slate approach: Remove ALL o_wsale_products_opt_* classes, then add positive ones from suggestedClasses
     */
    applySuggestedClasses(editingElement, suggestedClasses) {
        if (!suggestedClasses || typeof suggestedClasses !== 'string') {
            return;
        }

        // 1. Clean slate: Remove ALL existing design classes
        const currentClasses = Array.from(editingElement.classList);
        const keepRoundness = editingElement.matches(".o_wishlist_table");
        const designClasses = currentClasses.filter(
            cls => cls.startsWith('o_wsale_products_opt_')
                && !(keepRoundness && cls.startsWith(ROUNDNESS_CLASS_PREFIX))
        );
        designClasses.forEach(cls => editingElement.classList.remove(cls));

        // 2. Apply new classes
        const newClasses = suggestedClasses.trim().split(/\s+/).filter(cls => cls && !cls.startsWith('!'));
        newClasses.forEach(cls => editingElement.classList.add(cls));
    }

    /**
     * Reverse of applySuggestedClasses for clean operations
     */
    cleanSuggestedClasses(editingElement, suggestedClasses) {
        if (!suggestedClasses || typeof suggestedClasses !== 'string') {
            return;
        }

        // Remove the positive classes that were added
        const classesToRemove = suggestedClasses.trim().split(/\s+/).filter(cls => cls && !cls.startsWith('!'));
        classesToRemove.forEach(cls => editingElement.classList.remove(cls));
    }
}

export class SetGapAction extends BuilderAction {
    static id = "setGap";

    isApplied() {
        return true;
    }

    getValue({ editingElement }) {
        return editingElement.style.getPropertyValue("--o-wsale-products-grid-gap");
    }

    apply({ editingElement, value }) {
        editingElement.style.setProperty("--o-wsale-products-grid-gap", value);
    }
}

registry.category("website-plugins").add(ProductsDesignPanelPlugin.id, ProductsDesignPanelPlugin);
