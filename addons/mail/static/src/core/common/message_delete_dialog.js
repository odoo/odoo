import { discussComponentRegistry } from "./discuss_component_registry";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, types, usePlugin, useProps } from "@odoo/owl";

import { Dialog } from "@web/core/dialog/dialog";

export class MessageDeleteDialog extends Component {
    static components = { Dialog };
    static template = "mail.MessageDeleteDialog";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            close: types.function([types.instanceOf(MouseEvent)]),
            message: types.instanceOf(this.store["mail.message"]),
            onConfirm: types.function([]),
        });
    }

    get messageComponent() {
        return discussComponentRegistry.get("Message");
    }

    onClickConfirm() {
        this.props.onConfirm();
        this.props.close();
    }
}

discussComponentRegistry.add("MessageDeleteDialog", MessageDeleteDialog);
