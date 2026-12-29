import { Dialog } from "@web/core/dialog/dialog";

import { Component, t, useProps } from "@odoo/owl";

export class ServerActionConfirmationDialog extends Component {
    static template = "web.ServerActionConfirmationDialog";
    static components = { Dialog };
    props = useProps({
        actionName: t.string(),
        confirm: t.function(),
        close: t.function(),
    });

    setup() {
        this.dontAskAgain = false;
    }

    confirm() {
        this.props.confirm(this.dontAskAgain);
        this.props.close();
    }
}
