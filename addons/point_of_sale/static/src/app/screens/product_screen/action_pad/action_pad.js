import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { Component, useProps, t } from "@odoo/owl";
import { SelectPartnerButton } from "@point_of_sale/app/screens/product_screen/control_buttons/select_partner_button/select_partner_button";
import { BackButton } from "@point_of_sale/app/screens/product_screen/action_pad/back_button/back_button";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

export const actionpadWidgetProps = {
    order: t.instanceOf(PosOrder),
    onClickMore: t.function().optional(),
    actionName: t.string().optional(),
    actionToTrigger: t.function(),
    showActionButton: t.boolean().optional(true),
    fastValidate: t.function().optional(),
    buttonClasses: t.string().optional(""),
    slots: t.object().optional(),
};

export class ActionpadWidget extends Component {
    static template = "point_of_sale.ActionpadWidget";
    static components = { SelectPartnerButton, BackButton };
    props = useProps(actionpadWidgetProps);

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
    }

    get currentOrder() {
        return this.props.order;
    }

    get partner() {
        return this.currentOrder.getPartner();
    }

    get showFastPaymentMethods() {
        return (
            this.pos.config.use_fast_payment &&
            this.pos.config.fast_payment_method_ids?.length &&
            this.pos.router.currentScreen() === "ProductScreen"
        );
    }
}
