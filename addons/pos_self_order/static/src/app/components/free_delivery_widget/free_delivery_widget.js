import { Component, markup, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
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

    get message() {
        const { missingAmount, minAmount } = this.props;
        const highlight = (value) =>
            markup`<b class="text-primary">${this.selfOrder.formatMonetary(value)}</b>`;
        return missingAmount < minAmount
            ? _t("Add %(amount)s to get free delivery", { amount: highlight(missingAmount) })
            : _t("Free delivery from %(amount)s", { amount: highlight(minAmount) });
    }

    get progress() {
        return Math.round(100 * (1 - this.props.missingAmount / this.props.minAmount));
    }
}
