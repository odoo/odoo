import { Component, t, useProps } from "@odoo/owl";
import { useSelfOrder } from "@pos_self_order/app/services/self_order_service";

export class FreeDeliveryWidget extends Component {
    static template = "pos_self_order.FreeDeliveryWidget";

    props = useProps({
        missingAmount: t.number(),
        minAmount: t.number(),
        showProgress: t.boolean().optional(),
    });

    setup() {
        this.selfOrder = useSelfOrder();
    }

    get progress() {
        return Math.round(100 * (1 - this.props.missingAmount / this.props.minAmount));
    }
}
