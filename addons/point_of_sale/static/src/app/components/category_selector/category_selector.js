import { Component, signal, usePlugin } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { pick } from "@web/core/utils/objects";
import { useSortable } from "@web/core/utils/sortable_owl";
import { PosUiPlugin } from "@point_of_sale/app/plugins/pos_ui_plugin";
import { computeNewSequences } from "@point_of_sale/utils";

export class CategorySelector extends Component {
    static template = "point_of_sale.CategorySelector";

    rootRef = signal.ref();

    setup() {
        this.ui = usePlugin(PosUiPlugin);
        this.pos = usePos();

        useSortable({
            ref: this.rootRef,
            elements: ".category-button",
            cursor: "move",
            enable: () =>
                this.pos.accessRight.canReorderCategories && this.pos.accessRight.canSortProducts,
            onDrop: (params) => this.reorderCategories(params),
        });
    }

    getSiblings(category) {
        const { rootCategories } = this.pos;
        return rootCategories.includes(category) ? rootCategories : category.parent_id.children;
    }

    async reorderCategories({ element, previous }) {
        const getCategory = (el) =>
            this.pos.models["pos.category"].get(Number(el.dataset.categoryId));
        const category = getCategory(element);
        const siblings = this.getSiblings(category);
        const others = siblings.filter((c) => c !== category);

        // All levels share the same list: skip the categories of the other levels.
        while (previous && !others.includes(getCategory(previous))) {
            previous = previous.previousElementSibling;
        }
        const previousCategory = previous && getCategory(previous);
        const index = previousCategory ? others.indexOf(previousCategory) + 1 : 0;
        if (siblings[index] === category) {
            return;
        }

        const nextCategories = others.slice(index);
        const sequences = computeNewSequences(
            previousCategory?.sequence ?? nextCategories[0].sequence - 1,
            nextCategories.map((c) => c.sequence)
        );
        const toResequence = [category, ...nextCategories].slice(0, sequences.length);
        toResequence.forEach((c, i) => c.update({ sequence: sequences[i] }));
        await this.pos.data.call(
            "pos.category",
            "web_resequence",
            [toResequence.map((c) => c.id), {}],
            { offset: sequences[0] }
        );
    }

    getCategoriesList(list, allParents, depth) {
        const categoriesList = [...list];
        list.forEach((item) => {
            if (item.id === allParents[depth]?.id) {
                categoriesList.push(
                    ...this.getCategoriesList(item.children, allParents, depth + 1)
                );
            }
        });
        return categoriesList;
    }

    getCategoriesAndSub() {
        const selected = this.pos.selectedCategory ? [this.pos.selectedCategory] : [];
        const allParents = selected.concat(this.pos.selectedCategory?.allParents || []).reverse();
        return this.getCategoriesList(this.pos.rootCategories, allParents, 0)
            .filter((c) => c.hasProductsToShow)
            .map(this.getChildCategoriesInfo, this);
    }

    getAncestorsAndCurrent() {
        const selectedCategory = this.pos.selectedCategory;
        return selectedCategory
            ? [undefined, ...selectedCategory.allParents, selectedCategory]
            : [selectedCategory];
    }

    getChildCategoriesInfo(category) {
        return {
            ...pick(category, "id", "name", "color"),
            imgSrc:
                this.pos.config.show_category_images && category.has_image
                    ? `/web/image?model=pos.category&field=image_128&id=${category.id}`
                    : undefined,
            isSelected: this.getAncestorsAndCurrent().includes(category),
            isChildren: this.getChildCategories(this.pos.selectedCategory).includes(category),
        };
    }

    getChildCategories(selectedCategory) {
        return selectedCategory ? selectedCategory.children : this.pos.rootCategories;
    }

    hasParent() {
        const selectedCategory = this.pos.selectedCategory;
        return !!(selectedCategory && selectedCategory.parent_id);
    }
    isAncestorOrSelected(category) {
        const selected = this.pos.selectedCategory;
        if (!selected) {
            return false;
        }
        return category.id === selected.id || selected.allParents.some((p) => p.id === category.id);
    }

    showCategoryImg(category) {
        return this.pos.config.show_category_images && category.imgSrc && !this.ui.isSmall();
    }
}
