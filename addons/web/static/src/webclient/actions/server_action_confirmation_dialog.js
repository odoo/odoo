import { Dialog } from "@web/core/dialog/dialog";

import { Component } from "@odoo/owl";

export class ServerActionConfirmationDialog extends Component {
    static template = "web.ServerActionConfirmationDialog";
    static components = { Dialog };
    static props = {
        actionName: String,
        confirm: Function,
        close: Function,
    };

    setup() {
        this.dontAskAgain = false;
    }

    confirm() {
        this.props.confirm(this.dontAskAgain);
        this.props.close();
    }
}
