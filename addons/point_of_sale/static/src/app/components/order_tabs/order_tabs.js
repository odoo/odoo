import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { Component, useProps, t } from "@odoo/owl";
import { ListContainer } from "@point_of_sale/app/components/list_container/list_container";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

export class OrderTabs extends Component {
    static template = "point_of_sale.OrderTabs";
    static components = {
        ListContainer,
    };
    props = useProps({
        orders: t.array(t.instanceOf(PosOrder)),
        class: t.string().optional(""),
    });
    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = useService("dialog");
    }
    async newFloatingOrder() {
        const order = this.pos.addNewOrder();
        this.pos.navigate("ProductScreen", {
            orderUuid: order.uuid,
        });
        return order;
    }
    getSortedOrders() {
        return this.props.orders.toSorted(
            (a, b) =>
                Boolean(this.getTerminalPaymentStatus(b)) -
                    Boolean(this.getTerminalPaymentStatus(a)) ||
                a.getName().localeCompare(b.getName())
        );
    }
    getTerminalPaymentStatus(order) {
        return !this.pos.isOrderDisplayed(order) && order.getTerminalPaymentStatus();
    }
    selectFloatingOrder(order) {
        if (order.uiState.backgroundPaymentState) {
            this.pos.openOrderFromTerminalPayment(order);
            return;
        }
        this.pos.setOrder(order);
        const previousOrderScreen = order.getScreenData();
        this.pos.navigate(previousOrderScreen?.name || "ProductScreen", {
            orderUuid: order.uuid,
        });
        this.dialog.closeAll();
    }
}
