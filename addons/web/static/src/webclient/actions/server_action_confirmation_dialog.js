/** @odoo-module **/

import { Dialog } from "@web/core/dialog/dialog";

import { Component } from "@odoo/owl";

export class ServerActionConfirmationDialog extends Component {
    setup() {
        this.dontAskAgain = false;
    }

    confirm() {
        this.props.confirm(this.dontAskAgain);
        this.props.close();
    }
}
ServerActionConfirmationDialog.template = "web.ServerActionConfirmationDialog";
ServerActionConfirmationDialog.components = { Dialog };
ServerActionConfirmationDialog.props = {
    actionName: String,
    confirm: Function,
    close: Function,
};
