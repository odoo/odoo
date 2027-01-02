import { registry } from "@web/core/registry";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillDestroy, useState } from "@odoo/owl";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { OrderDisplay } from "@point_of_sale/app/components/order_display/order_display";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";

export class SplitBillScreen extends Component {
    static template = "pos_restaurant.SplitBillScreen";
    static components = { Orderline, OrderDisplay, PriceFormatter };
    static props = {
        disallow: { type: Boolean, optional: true },
        orderUuid: { type: String },
    };

    setup() {
        this.pos = usePos();
        this.ui = useService("ui");
        this.qtyTracker = useState({});
        this.priceTracker = useState({});
        this.isTransferred = false;
        useRouterParamsChecker();

        onWillDestroy(() => {
            // Removing on all lines because the current order change during the split
            this.pos.models["pos.order.line"].map((l) => (l.uiState.splitQty = false));
        });
    }

    get currentOrder() {
        return this.pos.getOrder();
    }

    get orderlines() {
        return this.currentOrder.getOrderlines();
    }

    get newOrderPrice() {
        return Object.values(this.priceTracker).reduce((a, b) => a + b, 0);
    }

    getNumberOfProducts() {
        return Object.values(this.qtyTracker).reduce((a, b) => a + b, 0);
    }

    onClickLine(line) {
        const lines = line.getAllLinesInCombo();
        const comboRootLine = lines[0];
        const rootQty = comboRootLine.getQuantity();

        for (const line of lines) {
            const maxQty = line.getQuantity();
            const uuid = line.uuid;
            const currentQty = this.qtyTracker[uuid] || 0;

            if (!line.isPosGroupable() && !line.isPartOfCombo()) {
                this.qtyTracker[uuid] = currentQty === maxQty ? 0 : maxQty;
            } else {
                const selectedQty =
                    line.combo_parent_id && rootQty ? line.getQuantity() / rootQty : 1;

                const nextQty =
                    currentQty === maxQty ? 0 : Math.min(currentQty + selectedQty, maxQty);

                this.qtyTracker[uuid] = nextQty;
            }
            this.priceTracker[uuid] =
                (line.prices.total_included / line.qty) * this.qtyTracker[uuid];
            this.setLineQtyStr(line);
        }
    }

    _getOrderName(order) {
        return order.table_id?.table_number.toString() || order.floatingOrderName || "";
    }

    _getLatestOrderNameStartingWith(name) {
        return (
            this.pos
                .getOpenOrders()
                .map((order) => this._getOrderName(order))
                .filter((orderName) => orderName.slice(0, -1) === name)
                .sort((a, b) => a.slice(-1).localeCompare(b.slice(-1)))
                .at(-1) || name
        );
    }

    _getSplitOrderName(originalOrderName) {
        const latestOrderName = this._getLatestOrderNameStartingWith(originalOrderName);
        if (latestOrderName === originalOrderName) {
            return `${originalOrderName}B`;
        }
        const lastChar = latestOrderName[latestOrderName.length - 1];
        if (lastChar === "Z") {
            throw new Error("You cannot split the order into more than 26 parts!");
        }
        const nextChar = String.fromCharCode(lastChar.charCodeAt(0) + 1);
        return `${latestOrderName.slice(0, -1)}${nextChar}`;
    }

    get totOrderQty() {
        // Count what the screen lets you select: every line except the global
        // discount line, which is hidden here and recomputed on each split order.
        // Lines excluded from the global discount (gift cards, tips) are still
        // shown and selectable, so they must be counted.
        const discountProductId = this.pos.config.discount_product_id?.id;
        return this.currentOrder.lines.reduce(
            (sum, line) => sum + (line.product_id.id !== discountProductId ? line.qty : 0),
            0
        );
    }

    async paySplittedOrder() {
        const totalQty = this.totOrderQty;
        const selectedQty = this.getNumberOfProducts();

        if (selectedQty > 0 && selectedQty < totalQty) {
            const originalOrder = this.currentOrder;
            await this.createSplittedOrder();
            originalOrder.setScreenData({ name: "SplitBillScreen" });
        }
        this.pos.pay();
    }

    async transferSplittedOrder(event) {
        // Prevents triggering the 'startTransferOrder' event listener
        event.stopPropagation();
        const totalQty = this.totOrderQty;
        const selectedQty = this.getNumberOfProducts();
        if (selectedQty > 0 && selectedQty !== totalQty) {
            this.isTransferred = true;
            await this.createSplittedOrder();
        }
        this.pos.startTransferOrder();
    }
    async handleDiscountLines(originalOrder, newOrder) {
        const discountPercentage = originalOrder.globalDiscountPc;
        if (!this.isTransferred && discountPercentage) {
            await this.pos.applyDiscount(discountPercentage, newOrder);
        }
    }
    async _createNewSplitOrder(originalOrder, newOrderName, curOrderUuid) {
        const newOrder = this.pos.createNewOrder({
            preset_id: originalOrder.preset_id,
            preset_time: originalOrder.preset_time,
            fiscal_position_id: originalOrder.fiscal_position_id,
        });
        newOrder.setPricelist(originalOrder.pricelist_id);
        newOrder.floating_order_name = newOrderName;
        newOrder.uiState.splittedOrderUuid = curOrderUuid;
        originalOrder.uiState.splittedOrderUuid = newOrder.uuid;

        // Create lines for the new order
        const comboMap = new Map();
        const lineToDel = [];
        const newCourses = new Map();
        for (const line of originalOrder.lines) {
            if (this.qtyTracker[line.uuid]) {
                let newCourse;
                if (line.course_id) {
                    // Create courses in the new order
                    const { course_id: oldCourse } = line;
                    const courseIndex = oldCourse.index;
                    newCourse = newCourses.get(courseIndex);
                    if (!newCourse) {
                        newCourse = this.pos.models["restaurant.order.course"].create({
                            order_id: newOrder,
                            index: courseIndex,
                        });
                        newCourses.set(courseIndex, newCourse);
                    }
                }
                const data = { ...line.raw };

                // Combo lines will be relinked by the children
                delete data.combo_line_ids;
                delete data.uuid;
                delete data.id;
                const newLine = this.pos.models["pos.order.line"].create(
                    {
                        ...data,
                        qty: this.qtyTracker[line.uuid],
                        order_id: newOrder.id,
                        course_id: newCourse?.id,
                    },
                    false,
                    true
                );

                newLine.setHasChange(false);

                if (line.combo_line_ids.length > 0) {
                    for (const comboLine of line.combo_line_ids) {
                        comboMap.set(comboLine.uuid, newLine);
                    }
                }

                if (line.combo_parent_id) {
                    newLine.combo_parent_id = comboMap.get(line.uuid);
                }

                if (line.getQuantity() === this.qtyTracker[line.uuid]) {
                    lineToDel.push(line);
                } else {
                    const newQty = line.getQuantity() - this.qtyTracker[line.uuid];
                    line.update({ qty: newQty });
                }

                this.pos.handlePreparationHistory(
                    originalOrder.last_order_preparation_change.lines,
                    newOrder.last_order_preparation_change.lines,
                    line,
                    newLine,
                    this.qtyTracker[line.uuid]
                );
            }
        }

        for (const line of lineToDel) {
            line.delete();
        }
        await this.handleDiscountLines(originalOrder, newOrder);
        return newOrder;
    }
    async createSplittedOrder() {
        const curOrderUuid = this.currentOrder.uuid;
        const originalOrder = this.pos.models["pos.order"].find((o) => o.uuid === curOrderUuid);

        // Guard to prevent multiple simultaneous split of the same order
        if (originalOrder.uiState.isSplitInProgress) {
            return;
        }
        originalOrder.uiState.isSplitInProgress = true;
        try {
            const originalOrderName = this._getOrderName(originalOrder);
            const newOrderName = this._getSplitOrderName(originalOrderName);
            const newOrder = await this._createNewSplitOrder(
                originalOrder,
                newOrderName,
                curOrderUuid
            );
            await this.pos.syncAllOrders({ orders: [originalOrder, newOrder] });
            originalOrder.customer_count -= 1;
            originalOrder.setScreenData({ name: "ProductScreen" });
            this.pos.selectedOrderUuid = null;
            this.pos.setOrder(newOrder);
            this.back();
        } finally {
            originalOrder.uiState.isSplitInProgress = false;
        }
    }

    setLineQtyStr(line) {
        const splitQty = this.qtyTracker[line.uuid];
        line.uiState.splitQty = `${splitQty} / ${line.getQuantityStr().unitPart}`;
    }

    back() {
        this.pos.navigate("ProductScreen", {
            orderUuid: this.pos.selectedOrderUuid,
        });
    }
    adjustFontSize(amount) {
        const length = amount.toString().length;
        if (length > 11) {
            return "6vw";
        } else if (length > 9) {
            return "8vw";
        } else {
            return "10vw";
        }
    }
}

registry.category("pos_pages").add("SplitBillScreen", {
    name: "SplitBillScreen",
    component: SplitBillScreen,
    route: `/pos/ui/${odoo.pos_config_id}/splitting/{string:orderUuid}`,
    params: {
        orderUuid: true,
        orderFinalized: false,
    },
});
