import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { withoutTransition } from "@html_builder/core/core_builder_action_plugin";
import { useDomState } from "@html_builder/core/utils";
import { useProps, t } from "@odoo/owl";
import { registry } from "@web/core/registry";

export class HeaderElementOption extends BaseOptionComponent {
    static id = "header_element_option";
    static template = "website.HeaderElementOption";
    props = useProps({ variable: t.string() });

    setup() {
        super.setup();
        this.state = useDomState((el) => {
            el = el.querySelector(":scope > a, .o_search_btn, .oe_search_button") || el;
            return withoutTransition(el, () => {
                const style = getComputedStyle(el);
                return { color: style.color, bgColor: style.backgroundColor };
            });
        });
    }
}

registry.category("website-options").add(HeaderElementOption.id, HeaderElementOption);
