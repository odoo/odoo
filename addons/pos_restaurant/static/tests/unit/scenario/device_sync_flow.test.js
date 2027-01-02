import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, waitFor } from "@odoo/hoot-dom";
import { contains, MockServer } from "@web/../tests/web_test_helpers";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...ResUiUtils };

definePosModels();
describe.current.tags("desktop");

function createOrderFromOtherDevice(store, tableId, values = {}) {
    return MockServer.env["pos.order"].create({
        config_id: store.config.id,
        session_id: store.session.id,
        table_id: tableId,
        lines: [[0, 0, { product_id: 5, qty: 1, price_unit: 2.2 }]],
        ...values,
    });
}

test("test_synchronisation_of_orders: an order paid from another device is shown as paid", async () => {
    const store = await setupAndMountPosApp();
    const orderId = createOrderFromOtherDevice(store, 2);
    await store.deviceSync.readDataFromServer();
    await animationFrame();

    MockServer.env["pos.order"].write([orderId], { state: "paid" });
    await store.deviceSync.readDataFromServer();
    store.navigate("TicketScreen");
    await waitFor(".ticket-screen");
    await contains(".ticket-screen .pos-search-bar .filter").click();
    await contains(".ticket-screen .pos-search-bar .filter li:contains('Paid')").click();
    await contains(".ticket-screen .order-row:contains('Paid')").click();

    expect(".ticket-screen .order-row .badge:contains('Paid')").toHaveCount(1);
    expect(".ticket-screen .leftpane .orderline:contains('TEST')").toHaveCount(1);
    expect(".ticket-screen .load-order-button").toHaveCount(0);
});

test("test_guest_count_not_asked_on_other_device", async () => {
    const store = await setupAndMountPosApp({ use_presets: true });
    const preset = store.models["pos.preset"].get(1);
    preset.use_guest = true;
    createOrderFromOtherDevice(store, 2, { preset_id: preset.id, customer_count: 6 });
    await store.deviceSync.readDataFromServer();
    await animationFrame();

    await Utils.clickTable("1");

    expect(".modal").toHaveCount(0);
    expect(store.getOrder().getCustomerCount()).toBe(6);
});

test("pos_restaurant_sync: transferring an empty order opens the destination table", async () => {
    const store = await setupAndMountPosApp();

    await Utils.clickTable("1");
    await Utils.clickTransferButton();
    await Utils.clickTable("2");
    await Utils.clickDisplayedProduct("TEST");

    expect(store.getOrder().table_id.id).toBe(3);
    expect(store.getOrder().lines).toHaveLength(1);
});
