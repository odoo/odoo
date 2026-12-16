import { Component, useProps, t } from "@odoo/owl";
import { useSelfOrder } from "@pos_self_order/app/hooks/use_self_order";

export class CancelPopup extends Component {
    static template = "pos_self_order.CancelPopup";
    props = useProps({
        title: t.string(),
        confirm: t.function(),
        close: t.function(),
    });

    setup() {
        this.selfOrder = useSelfOrder();
    }

    confirm() {
        this.props.close();
        this.props.confirm();
    }
}
