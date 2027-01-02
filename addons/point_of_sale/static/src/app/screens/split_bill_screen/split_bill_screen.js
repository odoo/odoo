import { Component, useProps, proxy, t } from "@odoo/owl";
import { OrderDisplay } from "@point_of_sale/app/components/order_display/order_display";
import { Orderline } from "@point_of_sale/app/components/orderline/orderline";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { registry } from "@web/core/registry";

export class SplitBillScreen extends Component {
    static template = "point_of_sale.SplitBillScreen";
    static components = { Orderline, OrderDisplay, PriceFormatter };

    props = useProps({
        orderUuid: t.string(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.qtyTracker = proxy({});

        useRouterParamsChecker(this.constructor.name);
    }

    get currentOrder() {
        return this.pos.getOrder();
    }

    get newOrderPrice() {
        return this.currentOrder.lines.reduce((total, line) => {
            const qty = this.qtyTracker[line.uuid];
            return qty ? total + (line.prices.total_included / line.qty) * qty : total;
        }, 0);
    }

    getNumberOfProducts() {
        return Object.values(this.qtyTracker).reduce((a, b) => a + b, 0);
    }

    get isPartialSelection() {
        const selectedQty = this.getNumberOfProducts();
        return selectedQty > 0 && selectedQty < this.currentOrder.splittableQuantity;
    }

    onClickLine(line) {
        const lines = line.getAllLinesInCombo();
        const rootQty = lines[0].getQuantity();

        for (const comboLine of lines) {
            const maxQty = comboLine.getQuantity();
            const currentQty = this.qtyTracker[comboLine.uuid] || 0;

            if (!comboLine.isPosGroupable() && !comboLine.isPartOfCombo()) {
                this.qtyTracker[comboLine.uuid] = currentQty === maxQty ? 0 : maxQty;
            } else {
                const selectedQty = comboLine.combo_parent_id && rootQty ? maxQty / rootQty : 1;
                this.qtyTracker[comboLine.uuid] =
                    currentQty === maxQty ? 0 : Math.min(currentQty + selectedQty, maxQty);
            }
        }
    }

    _getOrderName(order) {
        return order.floatingOrderName;
    }

    _getSplitOrderName(name) {
        const lastSuffix =
            this.pos
                .getOpenOrders()
                .map((order) => this._getOrderName(order))
                .filter(
                    (orderName) => orderName.slice(0, -1) === name && /[B-Z]/.test(orderName.at(-1))
                )
                .map((orderName) => orderName.at(-1))
                .sort()
                .at(-1) || "A";
        if (lastSuffix === "Z") {
            throw new Error("You cannot split the order into more than 26 parts!");
        }
        return name + String.fromCharCode(lastSuffix.charCodeAt(0) + 1);
    }

    async paySplittedOrder() {
        if (this.isPartialSelection) {
            const originalOrder = this.currentOrder;
            await this.createSplittedOrder();
            originalOrder.setScreenData({ name: "SplitBillScreen" });
        }
        this.pos.pay();
    }

    _prepareSplitLineValues(line, split) {
        const data = { ...line.raw };
        // Combo lines will be relinked by the children
        delete data.combo_line_ids;
        delete data.uuid;
        delete data.id;
        delete data.prep_line_ids;
        delete data.custom_attribute_value_ids;
        return {
            ...data,
            qty: this.qtyTracker[line.uuid],
            order_id: split.newOrder.id,
        };
    }

    _copyCustomAttributeValues(line, newLine) {
        for (const value of line.custom_attribute_value_ids) {
            this.pos.models["product.attribute.custom.value"].create({
                custom_product_template_attribute_value_id:
                    value.custom_product_template_attribute_value_id,
                custom_value: value.custom_value,
                pos_order_line_id: newLine,
            });
        }
    }

    async _applySplitPricing(originalOrder, newOrder) {
        const { value, type } = originalOrder.globalDiscountPc;
        if (value) {
            await this.pos.applyDiscount(value, type, originalOrder);
            if (newOrder) {
                await this.pos.applyDiscount(value, type, newOrder);
            }
        }
        if (originalOrder.preset_id?.service_fee) {
            originalOrder.recomputeServiceFees();
            newOrder?.recomputeServiceFees();
        }
    }

    async _beforeSplitOrderSync(_split) {}

    linkSplitLines(_newLines) {}

    _transferPrepLines(line, newLine, split) {
        if (!split.prepOrder) {
            return;
        }
        let toTransfer = this.qtyTracker[line.uuid];
        for (const prepLine of line.prep_line_ids) {
            const preparedQty = prepLine.quantity - prepLine.cancelled;
            const transferredQty = Math.min(preparedQty, toTransfer);
            if (transferredQty > 0) {
                const newPrepLine = this.pos.models["pos.prep.line"].create({
                    prep_order_id: split.prepOrder,
                    pos_order_line_id: newLine,
                    product_id: prepLine.product_id.id,
                    quantity: transferredQty,
                    attribute_value_ids: prepLine.attribute_value_ids,
                });
                split.prepLinePairs.push([prepLine.uuid, newPrepLine.uuid]);
                prepLine.quantity -= transferredQty;
                toTransfer -= transferredQty;
            }
            if (toTransfer === 0) {
                break;
            }
        }
    }

    async createSplittedOrder() {
        const originalOrder = this.currentOrder;
        const newOrderName = this._getSplitOrderName(this._getOrderName(originalOrder));

        const newOrder = this.pos.createNewOrder({
            preset_id: originalOrder.preset_id,
            preset_time: originalOrder.preset_time,
            fiscal_position_id: originalOrder.fiscal_position_id,
        });
        const split = {
            originalOrder,
            newOrder,
            prepOrder: originalOrder.prep_order_ids.length
                ? this.pos.models["pos.prep.order"].create({ pos_order_id: newOrder })
                : null,
            prepLinePairs: [],
        };
        newOrder.setPricelist(originalOrder.pricelist_id);
        newOrder.floating_order_name = newOrderName;
        newOrder.uiState.splittedOrderUuid = originalOrder.uuid;
        originalOrder.uiState.splittedOrderUuid = newOrder.uuid;

        const newLines = new Map();
        const lineToDel = [];
        for (const line of originalOrder.lines) {
            const qty = this.qtyTracker[line.uuid];
            if (!qty) {
                continue;
            }
            const newLine = this.pos.models["pos.order.line"].create(
                this._prepareSplitLineValues(line, split),
                false,
                true
            );
            newLine.setHasChange(false);
            this._copyCustomAttributeValues(line, newLine);
            if (line.combo_parent_id) {
                newLine.combo_parent_id = newLines.get(line.combo_parent_id);
            }
            newLines.set(line, newLine);

            if (qty === line.getQuantity()) {
                lineToDel.push(line);
            } else {
                line.update({ qty: line.getQuantity() - qty });
            }
            this._transferPrepLines(line, newLine, split);
        }

        this.linkSplitLines(newLines);
        for (const line of lineToDel) {
            line.delete();
        }
        await this._applySplitPricing(originalOrder, newOrder);
        await this._beforeSplitOrderSync(split);
        await this.pos.syncAllOrders({ orders: [originalOrder, newOrder] });
        await this.pos.onPrepLinesSynced(split.prepLinePairs);
        originalOrder.setScreenData({ name: "ProductScreen" });
        this.pos.selectedOrderUuid = null;
        this.pos.setOrder(newOrder);
        this.back();
        return newOrder;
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
