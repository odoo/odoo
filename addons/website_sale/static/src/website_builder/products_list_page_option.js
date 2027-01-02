import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";
import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { products_sort_mapping } from "@website_sale/website_builder/shared";
import { registry } from "@web/core/registry";

export class ProductsListPageOption extends BaseOptionComponent {
    static id = "products_list_page_option";
    static template = "website_sale.ProductsListPageOption";

    setup() {
        super.setup();
        this.products_sort_mapping = products_sort_mapping;
        this.domState = useDomState((el) => ({
            hasThemeAnimation: !!getCSSVariableValue(
                "wanim-theme-target",
                getHtmlStyle(el.ownerDocument)
            ),
        }));
    }
}

registry.category("website-options").add(ProductsListPageOption.id, ProductsListPageOption);
