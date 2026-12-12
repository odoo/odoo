import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { registry } from "@web/core/registry";

export class ExtraFieldRowOption extends BaseOptionComponent {
    static id = "extra_field_row_option";
    static template = "website_sale.ExtraFieldRowOption";
}

registry.category("website-options").add(ExtraFieldRowOption.id, ExtraFieldRowOption);
