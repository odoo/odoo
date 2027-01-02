import { describe, test, expect } from "@odoo/hoot";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { clickSplitAction, clickSplitOrderline } from "@point_of_sale/../tests/unit/ui_utils";

definePosModels();

test("_getSplitOrderName", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const screen = await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    const originalName = "T1";
    const result = screen._getSplitOrderName(originalName);
    expect(result).toBe("T1B");
    order.floating_order_name = "T12";
    expect(screen._getSplitOrderName(originalName)).toBe("T1B");
});

describe("onClickLine", () => {
    test("increments quantity and price tracker on regular line", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const screen = await mountWithCleanup(SplitBillScreen, {
            props: {
                orderUuid: order.uuid,
            },
        });
        const line = order.getOrderlines()[0];
        screen.onClickLine(line);
        expect(screen.qtyTracker[line.uuid]).toBe(1);
        expect(screen.newOrderPrice).toBe(115);
        screen.onClickLine(line);
        expect(screen.qtyTracker[line.uuid]).toBe(2);
    });

    test("handles combo line and its child lines", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        const comboTemplate = store.models["product.template"].get(7);
        const comboItem1 = store.models["product.combo.item"].get(1);
        const comboItem2 = store.models["product.combo.item"].get(3);
        const line = await store.addLineToOrder(
            {
                product_tmpl_id: comboTemplate,
                payload: [
                    [
                        {
                            combo_item_id: comboItem1,
                            qty: 2,
                        },
                        {
                            combo_item_id: comboItem2,
                            qty: 1,
                        },
                    ],
                    [],
                ],
                configure: true,
            },
            order
        );
        const parentLine = order.lines[0];
        parentLine.setQuantity(2, Boolean(parentLine.combo_line_ids?.length));
        expect(order.lines.length).toBe(3);
        expect(line.product_id.product_tmpl_id).toBe(comboTemplate);
        expect(line.combo_line_ids.length).toBe(2);
        expect(line.combo_line_ids[0].product_id.id).toBe(comboItem1.product_id.id);
        expect(line.combo_line_ids[1].product_id.id).toBe(comboItem2.product_id.id);
        expect(line.combo_line_ids[0].getQuantity()).toBe(4);
        const screen = await mountWithCleanup(SplitBillScreen, {
            props: {
                orderUuid: order.uuid,
            },
        });
        screen.onClickLine(order.lines[0]);
        expect(screen.qtyTracker[order.lines[0].uuid]).toBe(1);
        expect(screen.qtyTracker[order.lines[1].uuid]).toBe(2);
        expect(screen.qtyTracker[order.lines[2].uuid]).toBe(1);
        screen.onClickLine(order.lines[1]);
        expect(screen.qtyTracker[order.lines[0].uuid]).toBe(2);
        expect(screen.qtyTracker[order.lines[1].uuid]).toBe(4);
        expect(screen.qtyTracker[order.lines[2].uuid]).toBe(2);
        screen.onClickLine(order.lines[2]);
        expect(screen.qtyTracker[order.lines[0].uuid]).toBe(0);
        expect(screen.qtyTracker[order.lines[1].uuid]).toBe(0);
        expect(screen.qtyTracker[order.lines[2].uuid]).toBe(0);
    });
});

test("_getOrderName", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const screen = await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    expect(screen._getOrderName({ floatingOrderName: "ToGo" })).toBe("ToGo");
});

test("Retail: paying a part of the order splits it", async () => {
    const store = await setupPosEnv();
    store.config.module_pos_restaurant = false;
    const order = await getFilledOrder(store);
    store.models["product.attribute.custom.value"].create({
        custom_product_template_attribute_value_id:
            store.models["product.template.attribute.value"].get(7),
        custom_value: "Engrave: John",
        pos_order_line_id: order.lines[0],
    });
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    expect(".splitbill-screen .pay-split-order").toHaveCount(1);
    expect(".splitbill-screen .split-order-button").toHaveCount(0);
    expect(".splitbill-screen .transfer-split-order").toHaveCount(0);

    await clickSplitOrderline("TEST");
    expect(".splitbill-screen .orderline .qty:first").toHaveText("1 / 3");

    let payCalled = false;
    store.pay = () => {
        payCalled = true;
    };
    await clickSplitAction("Payment");

    expect(payCalled).toBe(true);
    expect(store.getOpenOrders()).toHaveLength(2);
    const newOrder = store.getOrder();
    expect(newOrder).not.toBe(order);
    expect(newOrder.lines.map((l) => l.getQuantity())).toEqual([1]);
    expect(order.lines.map((l) => l.getQuantity())).toEqual([2, 2]);
    // The custom attribute value is copied to both lines, not moved off the original.
    const hasEngraving = (line) =>
        line.custom_attribute_value_ids.some((v) => v.custom_value === "Engrave: John");
    expect(hasEngraving(order.lines[0])).toBe(true);
    expect(hasEngraving(newOrder.lines[0])).toBe(true);
});
