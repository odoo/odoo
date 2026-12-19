import { registry } from "@web/core/registry";
import { ProductCategories } from "./product_categories";
import { ProductCategoriesMenu } from "./product_categories_menu";

const ProductCategoriesEdit = (I) =>
    class extends I {
        editMode = true;
    };

registry
    .category("public.interactions.edit")
    .add("website_sale.product_categories", {
        Interaction: ProductCategories,
        mixin: ProductCategoriesEdit,
    })
    .add("website_sale.product_categories_menu", {
        Interaction: ProductCategoriesMenu,
        mixin: ProductCategoriesEdit,
    });

registry.category("public.interactions.preview").add("website_sale.product_categories", {
    Interaction: ProductCategories,
});
