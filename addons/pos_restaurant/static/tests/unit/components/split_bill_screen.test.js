import { describe, test, expect } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { SplitBillScreen } from "@pos_restaurant/app/screens/split_bill_screen/split_bill_screen";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

test.tags("desktop");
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
});

describe("onClickLine", () => {
    test.tags("desktop");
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
        expect(screen.priceTracker[line.uuid] > 0).toBe(true);
        screen.onClickLine(line);
        expect(screen.qtyTracker[line.uuid]).toBe(2);
    });

    test.tags("desktop");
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

test.tags("desktop");
test("_getOrderName", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const screen = await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    expect(screen._getOrderName({ table_id: { table_number: 3 } })).toBe("3");
    expect(screen._getOrderName({ floatingOrderName: "ToGo" })).toBe("ToGo");
    expect(screen._getOrderName({})).toBe("");
});

test("setLineQtyStr", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    // Click the orderline twice in DOM to set split qty to 2
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();
    const line = order.getOrderlines()[0];
    expect(line.uiState.splitQty).toBe("2 / 3");
});

test("createSplittedOrder", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const table = store.models["restaurant.table"].get(2);
    order.table_id = table;
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    // Click the first orderline twice via DOM
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();
    // Click Split button
    await contains('.splitbill-screen .pay-button button:contains("Split")').click();
    await animationFrame();
    const originalUUID = order.uuid;
    const currentOrder = store.getOrder();
    expect(currentOrder.floating_order_name).toBe("1B");
    expect(currentOrder.uuid).not.toBe(originalUUID);
    expect(currentOrder.getOrderlines().length).toBe(1);
    expect(currentOrder.getOrderlines()[0].getQuantity()).toBe(2);
    expect(order.getOrderlines()[0].getQuantity()).toBe(1);
});

test("createSplittedOrder syncs the guests left on the original order", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.table_id = store.models["restaurant.table"].get(2);
    order.setCustomerCount(4);
    const syncedCounts = [];
    const originalSync = store.syncAllOrders.bind(store);
    store.syncAllOrders = (options) => {
        syncedCounts.push(order.getCustomerCount());
        return originalSync(options);
    };
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();
    await contains('.splitbill-screen .pay-button button:contains("Split")').click();
    await animationFrame();

    expect(syncedCounts).toEqual([3]);
    expect(order.getCustomerCount()).toBe(3);
});

test("paySplittedOrder splits partial selection then calls pay", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    // Click the first orderline once via DOM
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();

    let payCalled = false;
    store.pay = () => {
        payCalled = true;
    };

    // Click Pay button
    await contains('.splitbill-screen .pay-button button:contains("Pay")').click();
    await animationFrame();

    expect(payCalled).toBe(true);
    expect(store.getOpenOrders().length).toBe(2);
});

test("transferSplittedOrder splits partial selection then starts transfer", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    await mountWithCleanup(SplitBillScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    // Click the first orderline once via DOM
    await contains('.splitbill-screen .orderline .product-name:contains("TEST"):first').click();
    await animationFrame();

    let transferCalled = false;
    store.startTransferOrder = () => {
        transferCalled = true;
    };

    // Click Transfer button
    await contains('.splitbill-screen .pay-button button:contains("Transfer")').click();
    await animationFrame();

    expect(transferCalled).toBe(true);
    expect(store.getOpenOrders().length).toBe(2);
});
