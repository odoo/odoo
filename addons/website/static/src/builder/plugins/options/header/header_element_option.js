import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useProps, t } from "@odoo/owl";
import { registry } from "@web/core/registry";

export class HeaderElementOption extends BaseOptionComponent {
    static id = "header_element_option";
    static template = "website.HeaderElementOption";
    props = useProps({ variable: t.string() });
}

registry.category("website-options").add(HeaderElementOption.id, HeaderElementOption);
