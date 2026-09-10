
import { Plugin } from "@html_editor/plugin";
import { BuilderAction } from "@html_builder/core/builder_action";
import { registry } from "@web/core/registry";

export class WishlistPageOptionPlugin extends Plugin {
    static id = "wishlistPageOption";
    resources = {
        builder_actions: {
            WishlistGridColumnsAction,
            WishlistMobileColumnsAction,
            WishlistSetGapAction,
        },
        dirty_trackers: {
            selector: ".o_wishlist_table",
            dirtyClass: "o_dirty_product_design_list",
            match: "self",
        },
        product_design_list_to_save: {
            selector: ".o_wishlist_table",
            getData(el) {
                const data = {
                    wishlist_grid_columns: parseInt(el.dataset.wishlistGridColumns) || 5,
                    wishlist_mobile_columns: parseInt(el.dataset.wishlistMobileColumns) || 2,
                };

                const gap = el.style.getPropertyValue("--o-wsale-wishlist-grid-gap").trim();
                if (gap && gap !== el.dataset.initialGap) {
                    data.wishlist_gap = gap;
                }
                const designClasses = Array.from(el.classList)
                    .filter((className) => className.startsWith("o_wsale_products_opt_"))
                    .sort()
                    .join(" ");
                const initialDesignClasses = (el.dataset.initialDesignClasses || "")
                    .split(" ")
                    .filter(Boolean)
                    .sort()
                    .join(" ");
                if (designClasses && designClasses !== initialDesignClasses) {
                    data.wishlist_opt_products_design_classes = designClasses;
                }
                return data;
            },
        },
    };
}

export class WishlistGridColumnsAction extends BuilderAction {
    static id = "wishlistGridColumns";

    isApplied({ editingElement, value }) {
        return parseInt(editingElement.dataset.wishlistGridColumns) === value;
    }
    getValue({ editingElement }) {
        return parseInt(editingElement.dataset.wishlistGridColumns);
    }
    apply({ editingElement, value }) {
        editingElement.dataset.wishlistGridColumns = value;
    }
}

export class WishlistMobileColumnsAction extends BuilderAction {
    static id = "wishlistMobileColumns";

    isApplied({ editingElement, value }) {
        return parseInt(editingElement.dataset.wishlistMobileColumns) === value;
    }
    getValue({ editingElement }) {
        return parseInt(editingElement.dataset.wishlistMobileColumns);
    }
    apply({ editingElement, value }) {
        editingElement.dataset.wishlistMobileColumns = value;
    }
}

export class WishlistSetGapAction extends BuilderAction {
    static id = "wishlistSetGap";

    isApplied() {
        return true;
    }

    getValue({ editingElement }) {
        return editingElement.style.getPropertyValue("--o-wsale-wishlist-grid-gap");
    }

    apply({ editingElement, value }) {
        editingElement.style.setProperty("--o-wsale-wishlist-grid-gap", value);
    }
}

registry
    .category("website-plugins")
    .add(WishlistPageOptionPlugin.id, WishlistPageOptionPlugin);
