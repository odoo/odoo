import { Component, useProps } from "@odoo/owl";

import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { ViewButton } from "@web/views/view_button/view_button";

export class PAVAddToProductsButton extends Component {
    props = useProps(standardFieldProps);
    static template = "product.PAVAddToProductsButton";
    static components = { ViewButton };
}

registry.category("fields").add("pav_add_to_products_button", {
    component: PAVAddToProductsButton,
    additionalClasses: ["d-block", "text-start"],
});
