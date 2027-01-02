import { Component, useProps, xml } from "@odoo/owl";
import { LazyComponent } from "@web/core/lazy_component";
import { registry } from "@web/core/registry";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

class ConfiguratorLoader extends Component {
    static components = { LazyComponent };
    static template = xml`
        <LazyComponent
            bundle="'website.assets_configurator'"
            Component="'website.Configurator'"
            props="this.props"
        />
    `;
    props = useProps(standardActionServiceProps);
}

registry.category("actions").add("website_configurator", ConfiguratorLoader);
