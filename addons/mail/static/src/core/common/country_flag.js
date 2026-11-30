import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, t, usePlugin, useProps } from "@odoo/owl";

export class CountryFlag extends Component {
    static template = "mail.CountryFlag";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            class: t.string().optional(),
            country: t.instanceOf(this.store["res.country"]),
        });
    }
}
