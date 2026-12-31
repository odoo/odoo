import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, waitFor, waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { contains, MockServer, onRpc } from "@web/../tests/web_test_helpers";
import { setupAndMountPosApp, waitUntilOrdersSynced } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...ResUiUtils };

describe.current.tags("desktop");

definePosModels();

const getServerOrder = (order) => MockServer.env["pos.order"].browse(order.id)[0];
const getServerLine = (line) => MockServer.env["pos.order.line"].browse(line.id)[0];
const getServerCourses = (order) =>
    MockServer.env["restaurant.order.course"].search_read([["order_id", "=", order.id]]);

async function setupApp(config = {}) {
    return setupAndMountPosApp({ set_tip_after_payment: false, ...config });
}

/**
 * Opens table 1, adds a product and leaves the table so that the order is synced,
 * then reopens it.
 */
async function reopenSyncedOrder(store) {
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    const order = store.getOrder();
    await leaveTable(store);
    await Utils.clickTable("1");
    expect(store.getOrder().uuid).toBe(order.uuid);
    expect(order.isDirty()).toBe(false);
    return order;
}

async function leaveTable(store) {
    await Utils.clickPlanButton();
    await waitUntilOrdersSynced(store);
}

async function goToOrders(store) {
    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await waitUntilOrdersSynced(store);
}

async function addInternalNote(note) {
    await Utils.clickControlButton("Note");
    await contains(".modal textarea").edit(note);
    await Utils.confirmDialog();
}

async function setSelectedLineQuantity(quantity) {
    await Utils.clickNumpad(quantity);
    await waitFor(`.orderline .qty:contains('${quantity}')`);
}

async function clickNewOrder() {
    await contains(".floor-screen .new-order").click();
}

async function payWithCash(store) {
    await Utils.clickPayButton();
    await Utils.clickPaymentMethod("Cash");
    await Utils.clickValidatePayment();
    await waitFor(".feedback-screen");
    await waitUntilOrdersSynced(store);
}

test("test_sync_lines_qty_update", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);

    await contains(".orderline:contains('TEST')").click();
    await setSelectedLineQuantity("3");
    expect(order.isDirty()).toBe(true);
    await leaveTable(store);

    expect(getServerLine(order.lines[0]).qty).toBe(3);
    await Utils.clickTable("1");
    expect(order.isDirty()).toBe(false);
});

test("test_sync_lines_qty_update_ticket_screen", async () => {
    const store = await setupApp();
    await clickNewOrder();
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    await Utils.selectCustomer("Administrator");
    const order = store.getOrder();

    await goToOrders(store);
    await Utils.selectTicketOrder("Administrator");
    await Utils.loadSelectedOrder();
    await waitFor(".product-screen");
    await contains(".orderline:contains('TEST')").click();
    await setSelectedLineQuantity("3");
    await goToOrders(store);

    expect(getServerLine(order.lines[0]).qty).toBe(3);
    await Utils.selectTicketOrder("Administrator");
    expect(".ticket-screen .orderline .qty").toHaveText("3");
    await Utils.loadSelectedOrder();
    await waitFor(".product-screen .orderline .qty:contains('3')");
    expect(order.isDirty()).toBe(false);
});

test("test_sync_set_partner", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);

    await Utils.selectCustomer("Administrator");
    expect(order.isDirty()).toBe(true);
    await leaveTable(store);

    expect(getServerOrder(order).partner_id).toBe(3);
});

test("test_sync_set_note", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);
    expect(order.getSelectedOrderline()).toBe(undefined);

    await addInternalNote("Hello world");
    expect(order.isDirty()).toBe(true);
    await leaveTable(store);

    expect(JSON.parse(getServerOrder(order).internal_note)[0].text).toBe("Hello world");
});

test("test_sync_set_line_note", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);

    await contains(".orderline:contains('TEST')").click();
    await addInternalNote("Demo note");
    expect(order.isDirty()).toBe(true);
    await leaveTable(store);

    expect(JSON.parse(getServerLine(order.lines[0]).note)[0].text).toBe("Demo note");
});

test("test_sync_set_pricelist", async () => {
    const store = await setupApp({ use_pricelist: true });
    store.config.available_pricelist_ids = store.models["product.pricelist"].readMany([1, 2]);
    const order = await reopenSyncedOrder(store);

    await Utils.clickPricelist("Test Pricelist B");
    expect(order.isDirty()).toBe(true);
    await leaveTable(store);

    expect(getServerOrder(order).pricelist_id).toBe(2);
});

test("test_customer_alone_saved", async () => {
    const store = await setupApp();
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    const order = store.getOrder();
    await goToOrders(store);
    await Utils.clickRegister();
    await Utils.selectCustomer("Administrator");

    await goToOrders(store);

    expect(getServerOrder(order).partner_id).toBe(3);
    await Utils.clickRegister();
    await Utils.checkSelectedCustomer("Administrator");
});

test("test_combo_synchronisation", async () => {
    const store = await setupApp();
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Product combo");
    await Utils.configureAndConfirmCombo(["Wood chair", "Wood desk"]);
    const order = store.getOrder();
    await leaveTable(store);
    await Utils.clickTable("1");
    await Utils.selectCustomer("Administrator");
    await leaveTable(store);
    await Utils.clickTable("1");

    const [parent, ...children] = order.lines;
    expect(children).toHaveLength(2);
    expect(children.map((line) => line.combo_parent_id?.uuid)).toEqual([parent.uuid, parent.uuid]);
    expect(children.map((line) => getServerLine(line).combo_parent_id)).toEqual([
        parent.id,
        parent.id,
    ]);
    expect(".orderline-combo").toHaveCount(2);

    // Keeps "Course 1" filled, an empty course would be removed by the transfer
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    await Utils.clickCourseButton();
    await contains(".orderline .product-name:contains('Wood chair')").click();
    await Utils.clickControlButton("Transfer Course");
    await contains(".selection-item:contains('Course 2')").click();

    expect([parent, ...children].map((line) => line.course_id?.name)).toEqual([
        "Course 2",
        "Course 2",
        "Course 2",
    ]);
    await leaveTable(store);
    expect(children.map((line) => getServerLine(line).combo_parent_id)).toEqual([
        parent.id,
        parent.id,
    ]);
});

test("test_cancel_order_from_ui", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);
    const orderId = order.id;

    await Utils.clickControlButton("Cancel Order");
    await Utils.confirmDialog();
    await waitFor(".floor-screen");

    expect(MockServer.env["pos.order"].browse(orderId)[0].state).toBe("cancel");
    expect(store.models["pos.order"].get(orderId)).toBe(undefined);
    await goToOrders(store);
    expect(".ticket-screen .order-row").toHaveCount(0);
    await Utils.selectTicketFilter("Paid");
    expect(".ticket-screen .order-row").toHaveCount(0);
});

test("test_delete_line_release_table", async () => {
    const store = await setupApp();
    const order = await reopenSyncedOrder(store);
    const orderId = order.id;

    await contains(".orderline:contains('TEST')").click();
    await Utils.clickNumpad("backspace");
    await Utils.clickNumpad("backspace");
    await contains(".product-screen .leftpane .unbook-table").click();
    await waitFor(".floor-screen");
    expect(MockServer.env["pos.order"].browse(orderId)[0].state).toBe("cancel");

    await Utils.clickTable("1");
    expect(store.getOrder().uuid).not.toBe(order.uuid);
    expect(".orderline").toHaveCount(0);
});

test("test_pos_restaurant_course", async () => {
    let syncAnswer;
    onRpc("pos.order", "sync_from_ui", async () => {
        await syncAnswer?.promise;
    });
    const store = await setupApp();
    store.config.preparation_printer_ids = store.models["pos.printer"].filter(
        (printer) => printer.use_type === "preparation"
    );
    store.ticketPrinter.printOrderChanges = async () => true;
    store.ticketPrinter.printCourseTicket = async () => true;
    const courseNames = () => order.courses.map((course) => course.name);

    await Utils.clickTable("1");
    await Utils.clickCourseButton();
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    await Utils.clickCourseButton();
    await Utils.clickDisplayedProduct("TEST 2");
    await Utils.clickCourseButton();
    const order = store.getOrder();
    expect(courseNames()).toEqual(["Course 1", "Course 2", "Course 3"]);

    // The empty course is removed on "Order"
    await Utils.clickOrderButton();
    await waitFor(".floor-screen");
    await waitUntilOrdersSynced(store);
    await Utils.clickTable("1");
    expect(courseNames()).toEqual(["Course 1", "Course 2"]);
    expect(".actionpad .fire-btn").toHaveText("Fire Course 2");
    expect(".actionpad .fire-btn").toHaveClass("btn-primary");
    expect(".actionpad .pay-order-button").not.toHaveClass("btn-primary");

    // The empty course is removed on "Plan"
    await Utils.clickCourseButton();
    expect(courseNames()).toHaveLength(3);
    await leaveTable(store);
    await Utils.clickTable("1");
    expect(courseNames()).toEqual(["Course 1", "Course 2"]);

    // The empty course is removed on "Fire", and the order can't be opened while syncing
    await Utils.clickCourseButton();
    await contains(".order-course-name:contains('Course 2')").click();
    await advanceTime(2000);
    syncAnswer = Promise.withResolvers();
    await Utils.clickFireCourseButton();
    await waitFor(".floor-screen");
    await contains(".o_fp_table.syncing:has(.o_fp_table_number:contains('1'))").click();
    await waitFor(".o_notification:contains('This order is currently syncing')");
    expect(".floor-screen").toHaveCount(1);
    syncAnswer.resolve();
    await waitUntilOrdersSynced(store);
    await animationFrame();
    await Utils.clickTable("1");
    expect(courseNames()).toEqual(["Course 1", "Course 2"]);
    const [first, second] = getServerCourses(order).map((course) => course.fired_date);
    expect(Boolean(first && second)).toBe(true);
    expect(first).not.toBe(second);

    // All courses are removed along with the last orderlines
    await contains(".orderline:contains('TEST 2')").click();
    for (const remaining of [1, 0]) {
        await Utils.clickNumpad("backspace");
        await waitFor(".orderline.selected .qty:contains('0')");
        await Utils.clickNumpad("backspace");
        await waitUntil(() => order.lines.length === remaining);
    }
    await animationFrame();
    expect(".orderline").toHaveCount(0);
    expect(".order-course-name").toHaveCount(0);
});

test("test_direct_sales", async () => {
    const store = await setupApp();

    await clickNewOrder();
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    const unnamed = store.getOrder();
    await payWithCash(store);
    expect(getServerOrder(unnamed).floating_order_name).toBe(unnamed.tracking_number);

    await Utils.clickNextOrder();
    await waitFor(".floor-screen, .product-screen");
    if (store.router.currentScreen() !== "FloorScreen") {
        await Utils.clickPlanButton();
    }
    await clickNewOrder();
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    await contains(".product-screen .new-tab").click();
    await contains(".modal textarea").edit("Test");
    await Utils.confirmDialog();
    const named = store.getOrder();
    await payWithCash(store);
    expect(getServerOrder(named).floating_order_name).toBe("Test");

    await Utils.clickNextOrder();
    await waitFor(".floor-screen, .product-screen");
    if (store.router.currentScreen() !== "FloorScreen") {
        await Utils.clickPlanButton();
    }
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST", { exact: true });
    const onTable = store.getOrder();
    await payWithCash(store);
    expect(Boolean(getServerOrder(onTable).floating_order_name)).toBe(false);
    expect(getServerOrder(onTable).table_id).toBe(2);
});
