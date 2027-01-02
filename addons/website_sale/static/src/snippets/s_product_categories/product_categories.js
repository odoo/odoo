import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { renderToFragment } from "@web/core/utils/render";
import { Interaction } from "@web/public/interaction";

let batch = null;

/**
 * Fetch a category with its children, or the top-level categories without a category, in a
 * single call shared by the interactions that start together
 */
export function fetchCategories(categoryId) {
    if (!batch) {
        batch = { categoryIds: new Set(), withTopCategories: false };
        batch.response = sendBatch(batch);
    }
    if (categoryId) {
        batch.categoryIds.add(categoryId);
    } else {
        batch.withTopCategories = true;
    }
    return batch.response;
}

async function sendBatch(params) {
    await Promise.resolve(); // Let the interactions starting in the same tick join the batch
    batch = null;
    return rpc("/website_sale/snippet/product_categories", {
        category_ids: [...params.categoryIds],
        with_top_categories: params.withTopCategories,
    }).catch((error) => {
        console.warn(error);
        return { categories: {}, top_category_ids: [] };
    });
}

export class ProductCategories extends Interaction {
    static selector = ".s_product_categories";
    editMode = false;
    dynamicContent = {
        _root: {
            "t-att-class": () => ({
                o_product_categories_empty: !this.editMode && this.isEmpty(),
            }),
        },
    };

    setup() {
        this.categoryId = parseInt(this.el.dataset.parentCategoryId);
        this.response = this.categoryId
            ? fetchCategories(this.categoryId)
            : Promise.resolve({ categories: {} });
    }

    get showParent() {
        return !!this.el.dataset.showParent;
    }

    get showSeparator() {
        return !!this.el.dataset.showSeparator;
    }

    isEmpty() {
        return (
            !this.categoryData || (!this.showParent && !this.categoryData.child_categories.length)
        );
    }

    start() {
        this.waitFor(this.response).then(
            this.protectSyncAfterAsync(({ categories, can_rename_categories }) => {
                this.categoryData = categories[this.categoryId];
                this.canRenameCategories = can_rename_categories;
                this.renderColumn();
            })
        );
    }

    renderColumn() {
        // Kept when the interaction stops, for the editor to save the renamed categories
        const renamedEls = this.el.querySelectorAll(".o_dirty[data-oe-field='name']");
        this.el.replaceChildren(
            renderToFragment("website_sale.ProductCategoriesColumn", {
                categoryData: this.categoryData,
                showParent: this.showParent,
                showSeparator: this.showSeparator,
                editMode: this.editMode,
                canRename: this.editMode && this.canRenameCategories,
            })
        );
        // Keep the unsaved renames when the editor restarts the column, hidden if not displayed
        for (const renamedEl of renamedEls) {
            const nameSelector = `[data-oe-field='name'][data-oe-id='${renamedEl.dataset.oeId}']`;
            const nameEl = this.el.querySelector(nameSelector);
            renamedEl.classList.toggle("d-none", !nameEl);
            if (nameEl) {
                nameEl.replaceWith(renamedEl);
            } else {
                this.el.append(renamedEl);
            }
        }
    }
}

registry
    .category("public.interactions")
    .add("website_sale.product_categories", ProductCategories);
