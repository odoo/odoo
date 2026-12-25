import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { fetchCategories } from "./product_categories";

/** Add a column to the mega menu for each top-level category created after it */
export class ProductCategoriesMenu extends Interaction {
    static selector = ".s_product_categories_menu";
    editMode = false;

    setup() {
        this.response = fetchCategories();
    }

    start() {
        this.waitFor(this.response).then(
            this.protectSyncAfterAsync(({ top_category_ids }) => this.addColumns(top_category_ids))
        );
    }

    addColumns(topCategoryIds) {
        const columnEls = [...this.el.querySelectorAll(":scope > .s_product_categories")];
        if (!columnEls.length) {
            return;
        }
        const columnElByCategoryId = new Map(
            columnEls.map((el) => [parseInt(el.dataset.parentCategoryId), el])
        );
        let nextColumnEl = null;
        for (const categoryId of topCategoryIds.toReversed()) {
            let columnEl = columnElByCategoryId.get(categoryId);
            if (!columnEl) {
                columnEl = this.createColumn(categoryId, columnEls[0]);
                this.insert(
                    columnEl,
                    nextColumnEl || this.el,
                    nextColumnEl ? "beforebegin" : "beforeend",
                    !this.editMode // In edit mode, the column is kept on save to save its renames
                );
            }
            nextColumnEl = columnEl;
        }
    }

    /** Copy another column for the category, to keep its options */
    createColumn(categoryId, siblingEl) {
        const columnEl = siblingEl.cloneNode(false);
        columnEl.classList.remove(
            "o_product_categories_empty",
            "o_snippet_desktop_invisible",
            "o_snippet_mobile_invisible",
            "d-none",
            "d-lg-none"
        );
        columnEl.removeAttribute("id");
        columnEl.dataset.parentCategoryId = categoryId;
        return columnEl;
    }
}

registry
    .category("public.interactions")
    .add("website_sale.product_categories_menu", ProductCategoriesMenu);
