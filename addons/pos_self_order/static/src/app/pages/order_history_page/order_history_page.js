import { Component, usePlugin } from "@odoo/owl";
import { SelfOrderRouterPlugin } from "@pos_self_order/app/services/self_order_router_plugin";
import { useSelfOrder } from "@pos_self_order/app/services/self_order_service";
import { _t } from "@web/core/l10n/translation";

export class OrdersHistoryPage extends Component {
    static template = "pos_self_order.OrdersHistoryPage";

    async setup() {
        this.selfOrder = useSelfOrder();
        this.router = usePlugin(SelfOrderRouterPlugin);
    }

    get orders() {
        return this.selfOrder.models["pos.order"]
            .filter((o) => o.access_token)
            .sort((a, b) => b.id - a.id);
    }

    get lines() {
        return this.order.lines;
    }

    getPrice(line) {
        return line.displayPrice;
    }

    // Do not display service fee lines in the cart lines (see `getServiceFeePrice`)
    getLinesToDisplay(order) {
        return order.getOrderlines().filter((line) => !line.isServiceFeeLine());
    }

    getServiceFeePrice(order) {
        return order.serviceFeeLines.reduce((sum, line) => sum + this.getPrice(line), 0);
    }

    getOrderState(state) {
        return state === "draft" ? _t("Current") : state;
    }

    getNameAndDescription(line) {
        return {
            productName: line.constructFullProductName({ attributes: false }),
            attributes: line.constructAttributeString(),
        };
    }

    editOrder(order) {
        if (order.state === "draft") {
            this.selfOrder.selectedOrderUuid = order.uuid;
            this.router.navigate("cart");
        }
    }

    back() {
        this.router.navigate("default");
    }
}
