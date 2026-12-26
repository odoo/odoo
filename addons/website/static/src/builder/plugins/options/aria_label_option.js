import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { registry } from "@web/core/registry";
import { t, useProps } from "@odoo/owl";

export class AriaLabelOption extends BaseOptionComponent {
    static id = "aria_label_option";
    static template = "website.AriaLabelOption";
    props = useProps({ applyTo: t.string().optional() });
}

registry.category("website-options").add(AriaLabelOption.id, AriaLabelOption);
