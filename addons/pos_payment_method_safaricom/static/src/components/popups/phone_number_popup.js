import { Component, useProps, t, signal } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class PhoneNumberPopup extends Component {
    static components = { Dialog };
    static template = "pos_payment_method_safaricom.PhoneNumberPopup";
    props = useProps({
        close: t.function([]),
        confirm: t.function([t.string()]),
        defaultPhoneNumber: t.string().optional(""),
    });

    setup() {
        this.phoneNumber = signal(this.props.defaultPhoneNumber);
    }

    confirm() {
        this.props.confirm(this.phoneNumber());
        this.props.close();
    }
}
