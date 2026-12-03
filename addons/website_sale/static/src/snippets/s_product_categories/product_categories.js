import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { renderToFragment } from "@web/core/utils/render";
import { Interaction } from "@web/public/interaction";

let batch = null;

/**
 * Fetch the given category with its children, and the top-level categories. The interactions that
 * start together, like the ones of a mega menu, fetch them in a single call. If the call fails, no
 * category is returned.
 *
 * @param {number} [categoryId]
 * @returns {Promise<Object>} The `categories` that can be displayed, by ID, with their
 *     `child_categories`; the `top_category_ids`, by sequence; and whether the user
 *     `can_rename_categories`.
 */
export function fetchCategories(categoryId) {
    if (!batch) {
        const categoryIds = new Set();
        // Send the call once the interactions starting in the same tick have added their category
        const response = Promise.resolve()
            .then(() => {
                batch = null;
                return rpc("/website_sale/snippet/product_categories", {
                    category_ids: [...categoryIds],
                });
            })
            .catch((error) => {
                console.error(error);
                return { categories: {}, top_category_ids: [] };
            });
        batch = { categoryIds, response };
    }
    if (categoryId) {
        batch.categoryIds.add(categoryId);
    }
    return batch.response;
}

export class ProductCategories extends Interaction {
    static selector = ".s_product_categories";
    editMode = false;
    dynamicContent = {
        // Hide the snippet from visitors when it has nothing to display
        _root: {
            "t-att-class": () => ({
                o_product_categories_empty: !this.editMode && this.isEmpty(),
            }),
        },
    };

    setup() {
        // Join the call of the other columns, without delaying the page until it returns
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

    /**
     * Return whether the snippet has nothing to display: its category has no published products,
     * or it has no children with published products while its heading is hidden.
     *
     * @returns {boolean}
     */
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
        // The column is kept when the interaction stops, so that the editor can save the
        // categories renamed in it before saving the page, from which it is removed
        this.el.replaceChildren(
            renderToFragment("website_sale.ProductCategoriesColumn", {
                categoryData: this.categoryData,
                showParent: this.showParent,
                showSeparator: this.showSeparator,
                editMode: this.editMode,
                canRename: this.editMode && this.canRenameCategories,
            })
        );
    }
}

registry
    .category("public.interactions")
    .add("website_sale.product_categories", ProductCategories);
