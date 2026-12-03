import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, types, usePlugin, useProps } from "@odoo/owl";

export class Priority extends Component {
    static template = "mail.Priority";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            thread: types.instanceOf(this.store["mail.thread"]),
        });
    }

    get priorityDefinition() {
        return Object.fromEntries(this.props.thread.priority_definition);
    }

    get priority() {
        return Number(this.props.thread.priority);
    }

    get label() {
        return this.priorityDefinition[this.priority];
    }
}
