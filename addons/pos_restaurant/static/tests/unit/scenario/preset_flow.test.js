import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import {
    contains,
    makeMockServer,
    MockServer,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...ResUiUtils };
const { DateTime } = luxon;

definePosModels();

describe.current.tags("desktop");

test("test_guest_count_defaults_to_table_seats: a preset without guest selection keeps the seats", async () => {
    const store = await setupAndMountPosApp({ set_tip_after_payment: false });
    store.config.default_preset_id = store.models["pos.preset"].get(1); // "In"

    await Utils.clickTable("1");
    const order = store.getOrder();
    const { seats } = order.table_id;
    expect(seats).toBeGreaterThan(1);
    await contains(".product-screen .more-btn").click();
    await waitFor(`.modal .control-button:contains("Guest"):contains("${seats}")`);
    await contains(".modal-header .btn-close").click();

    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await Utils.clickPaymentMethod("Cash");
    await Utils.clickValidatePayment();

    expect(store.router.currentScreen()).toBe("FeedbackScreen");
    const [serverOrder] = MockServer.env["pos.order"].browse(order.id);
    expect(serverOrder.customer_count).toBe(seats);
});

test("test_floating_order_name_change_partner: the order name follows the customer", async () => {
    await makeMockServer();
    MockServer.env["res.partner"].create([
        { name: "Abigael", street: "123 Fake St" },
        { name: "Deco Addict", street: "456 Real St" },
    ]);
    const store = await setupAndMountPosApp({ set_tip_after_payment: false });
    const presets = store.models["pos.preset"];
    store.config.default_preset_id = presets.get(1); // "In"
    store.config.available_preset_ids = [presets.get(1), presets.get(4)];
    const orderRows = async () => {
        await Utils.clickOrders();
        await waitFor(".ticket-screen");
        const rows = queryAllTexts(".ticket-screen .order-row");
        await Utils.clickRegister();
        return rows;
    };

    await contains(".floor-screen .new-order").click();
    await Utils.selectPreset("Address Required Preset");
    const order = store.getOrder();
    await waitFor(".partner-list");
    await contains(`.partner-info:contains("Abigael")`).click();
    await Utils.checkSelectedCustomer("Abigael");
    expect(order.floating_order_name).toBe("Abigael");
    expect((await orderRows())[0]).toInclude("Abigael");

    await Utils.selectCustomer("Deco Addict");
    await Utils.checkSelectedCustomer("Deco Addict");
    expect(order.floating_order_name).toBe("Deco Addict");
    expect((await orderRows())[0]).toInclude("Deco Addict");

    await Utils.clickPartnerButton();
    await contains(".unselect-tag").click();
    await Utils.checkSelectedCustomer("Customer");
    expect(order.floating_order_name).toBe("");
    const rows = await orderRows();
    expect(rows).toHaveLength(1);
    expect(rows[0]).not.toInclude("Deco Addict");
});

test("test_cancel_future_order: a future order deleted from the ticket screen is cancelled", async () => {
    mockDate("2025-06-15 10:00:00");
    const store = await setupAndMountPosApp({ set_tip_after_payment: false });
    const preset = store.models["pos.preset"].get(2); // "Out"
    preset.identification = "name";
    preset.attendance_ids = [
        store.models["resource.calendar.attendance"].create({
            hour_from: 0,
            hour_to: 24,
            dayofweek: "0",
        }),
    ];

    await contains(".floor-screen .new-order").click();
    await animationFrame();
    await Utils.clickDisplayedProduct("TEST");
    await Utils.selectPreset("Out");
    await waitFor(".modal textarea");
    await contains(".modal textarea").edit("John");
    await Utils.confirmDialog();
    await contains('.modal button:contains("Tomorrow")').click();
    await contains(`.modal .preset-slot-button:visible:contains("3:00pm")`).click();
    await animationFrame();
    const order = store.getOrder();
    expect(order.isFutureDate).toBe(true);
    await Utils.clickPlanButton();

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    expect(order.isSynced).toBe(true);
    const orderId = order.id;
    await Utils.clickDeleteOrderOnTicket("John");
    await Utils.confirmDialog();

    expect(MockServer.env["pos.order"].browse(orderId)[0].state).toBe("cancel");
    expect(queryAllTexts(".ticket-screen .order-row")).toEqual([]);
});

test("test_futur_orders_are_not_cancelled: cancelling on close keeps the planned orders", async () => {
    mockDate("2025-06-15 10:00:00");
    const cancelled = [];
    let closingAttempts = 0;
    onRpc("pos.order", "cancel_order_from_pos", ({ args }) => {
        cancelled.push(...args[0]);
    });
    onRpc("pos.session", "close_session_from_ui", () =>
        ++closingAttempts === 1
            ? { status: false, type: "draft_orders", message: "Draft orders", redirect: false }
            : { status: true }
    );
    const store = await setupAndMountPosApp({ set_tip_after_payment: false });
    patchWithCleanup(store.router, { close() {} });
    patchWithCleanup(store.ticketPrinter, { async printSaleDetailsReceipt() {} });
    const createOrder = async (presetTime) => {
        const order = store.addNewOrder({ preset_time: presetTime });
        await store.addLineToOrder(
            { product_tmpl_id: store.models["product.template"].get(5), qty: 1 },
            order
        );
        await store.syncAllOrders({ orders: [order] });
        return order;
    };
    const presentOrder = await createOrder(DateTime.now());
    const futureOrder = await createOrder(DateTime.now().plus({ days: 1 }));
    const presentOrderId = presentOrder.id;

    await contains(".pos-rightheader button:has([data-icon='menu'])").click();
    await contains(".o_pos_burger_menu_actions button:contains('Close Register')").click();
    await waitFor(".close-pos-popup");
    await contains('.close-pos-popup button:contains("Close Register")').click();
    await contains('.modal button:contains("Cancel Orders")').click();
    await animationFrame();

    expect(cancelled).toEqual([presentOrderId]);
    expect(futureOrder.state).toBe("draft");
    expect(closingAttempts).toBe(2);
    expect(store.session.state).toBe("closed");
});
