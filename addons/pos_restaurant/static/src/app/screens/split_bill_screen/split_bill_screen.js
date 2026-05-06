import { Component, onWillDestroy, useProps, proxy, t } from "@odoo/owl";
import { OrderDisplay } from "@point_of_sale/app/components/order_display/order_display";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { _t } from "@web/core/l10n/translation";
import { localeCompare } from "@web/core/l10n/utils";
import { registry } from "@web/core/registry";

export class SplitBillScreen extends Component {
    static template = "pos_restaurant.SplitBillScreen";
    static components = { Orderline, OrderDisplay, PriceFormatter };

    props = useProps({
        disallow: t.boolean().optional(),
        orderUuid: t.string(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.qtyTracker = proxy({});
        this.priceTracker = proxy({});
        this.isTransferred = false;
        this.prepLinePairs = [];

        useRouterParamsChecker(this.constructor.name);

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
                .sort((a, b) => localeCompare(a.slice(-1), b.slice(-1)))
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
        return this.currentOrder.lines.reduce(
            (sum, line) => sum + (line.isGlobalDiscountApplicable() ? line.qty : 0),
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
        const { value, type } = originalOrder.globalDiscountPc;
        if (value) {
            await this.pos.applyDiscount(value, type, originalOrder);
            if (!this.isTransferred) {
                await this.pos.applyDiscount(value, type, newOrder);
            }
        }
    }

    async handleServiceFeeLines(originalOrder, newOrder) {
        if (originalOrder.preset_id?.service_fee) {
            originalOrder.recomputeServiceFees();
            if (!this.isTransferred) {
                newOrder.recomputeServiceFees();
            }
        }
    }

<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
    // Used to override inside `pos_restaurant_deposit`
    linkSplitLines(_newLines) {}

    async createSplittedOrder() {
        const curOrderUuid = this.currentOrder.uuid;
        const originalOrder = this.pos.models["pos.order"].find((o) => o.uuid === curOrderUuid);
        const originalOrderName = this._getOrderName(originalOrder);
        const newOrderName = this._getSplitOrderName(originalOrderName);

||||||| 46e688e2cf4f03cbe459ea483dd46c46705076fa
    async createSplittedOrder() {
        const curOrderUuid = this.currentOrder.uuid;
        const originalOrder = this.pos.models["pos.order"].find((o) => o.uuid === curOrderUuid);
        const originalOrderName = this._getOrderName(originalOrder);
        const newOrderName = this._getSplitOrderName(originalOrderName);

=======
    async _createNewSplitOrder(originalOrder, newOrderName, curOrderUuid) {
>>>>>>> 9d9bb9cfaa7ceaf88df357cbf60b0f77291d87e4
        const newOrder = this.pos.createNewOrder({
            preset_id: originalOrder.preset_id,
            preset_time: originalOrder.preset_time,
            fiscal_position_id: originalOrder.fiscal_position_id,
        });
        const prepOrder = originalOrder.prep_order_ids?.length
            ? this.pos.models["pos.prep.order"].create({
                  pos_order_id: newOrder,
              })
            : null;
        newOrder.setPricelist(originalOrder.pricelist_id);
        newOrder.floating_order_name = newOrderName;
        newOrder.uiState.splittedOrderUuid = curOrderUuid;
        originalOrder.uiState.splittedOrderUuid = newOrder.uuid;

        // Create lines for the new order
        const comboMap = new Map();
        const newLines = new Map();
        const lineToDel = [];
        const newCourses = new Map();
        const prepLinePairs = [];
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
                            name: _t("Course ") + courseIndex,
                        });
                        newCourses.set(courseIndex, newCourse);
                    }
                }
                const data = { ...line.raw };

                // Combo lines will be relinked by the children
                delete data.combo_line_ids;
                delete data.uuid;
                delete data.id;
                delete data.prep_line_ids;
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
                newLines.set(line, newLine);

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
                if (prepOrder) {
                    const prepLines = line.prep_line_ids;
                    let toTransfer = this.qtyTracker[line.uuid];
                    for (const prepLine of prepLines) {
                        const preparedQty = prepLine.quantity - prepLine.cancelled;
                        const transferredQty = Math.min(preparedQty, toTransfer);
                        if (transferredQty > 0) {
                            const newPrepLine = this.pos.models["pos.prep.line"].create({
                                prep_order_id: prepOrder,
                                pos_order_line_id: newLine,
                                product_id: prepLine.product_id.id,
                                quantity: transferredQty,
                                attribute_value_ids: prepLine.attribute_value_ids,
                            });
                            prepLinePairs.push([prepLine.uuid, newPrepLine.uuid]);
                            prepLine.quantity -= transferredQty;
                            toTransfer -= transferredQty;
                        }
                        if (toTransfer === 0) {
                            break;
                        }
                    }
                }
            }
        }

        this.linkSplitLines(newLines);
        for (const line of lineToDel) {
            line.delete();
        }
        await this.handleDiscountLines(originalOrder, newOrder);
        await this.handleServiceFeeLines(originalOrder, newOrder);
<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
        originalOrder.setCustomerCount(originalOrder.getCustomerCount() - 1);
||||||| 46e688e2cf4f03cbe459ea483dd46c46705076fa
=======
        // Stash the prep-line pairs so createSplittedOrder can reconcile them
        // after syncAllOrders (they are built here but consumed post-sync).
        this.prepLinePairs = prepLinePairs;
        return newOrder;
    }

    async createSplittedOrder() {
        const curOrderUuid = this.currentOrder.uuid;
        const originalOrder = this.pos.models["pos.order"].find((o) => o.uuid === curOrderUuid);
        const originalOrderName = this._getOrderName(originalOrder);
        const newOrderName = this._getSplitOrderName(originalOrderName);
        const newOrder = await this._createNewSplitOrder(originalOrder, newOrderName, curOrderUuid);
>>>>>>> 9d9bb9cfaa7ceaf88df357cbf60b0f77291d87e4
        await this.pos.syncAllOrders({ orders: [originalOrder, newOrder] });
<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
        await this.pos.onPrepLinesSynced(prepLinePairs);
||||||| 46e688e2cf4f03cbe459ea483dd46c46705076fa
        await this.pos.onPrepLinesSynced(prepLinePairs);
        originalOrder.customer_count -= 1;
=======
        await this.pos.onPrepLinesSynced(this.prepLinePairs);
        originalOrder.customer_count -= 1;
>>>>>>> 9d9bb9cfaa7ceaf88df357cbf60b0f77291d87e4
        originalOrder.setScreenData({ name: "ProductScreen" });
        this.pos.selectedOrderUuid = null;
        this.pos.setOrder(newOrder);
        this.back();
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
