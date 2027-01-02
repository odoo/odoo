import { test, expect } from "@odoo/hoot";
import { queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import {
    contains,
    makeServerError,
    MockServer,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { location } from "@web/core/browser/browser";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { shareEmployeePin } from "@pos_hr/../tests/unit/data/hr_employee.data";

definePosModels();

test("createNewOrder", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    expect(order.employee_id.id).toBe(2);
});
test("employeeIsAdmin", async () => {
    const store = await setupPosEnv();
    const emp = store.models["hr.employee"].get(2);
    store.setCashier(emp);
    expect(store.accessRight.employeeIsAdmin).toBe(true);
});
test("price mode follows the active cashier's price rights", async () => {
    const store = await setupPosEnv();
    const manager = store.models["hr.employee"].get(2);
    const cashier = store.models["hr.employee"].get(3);
    const restrictive = store.models["hr.employee"].get(4);

    store.config.restrict_price_control = true;
    store.setCashier(manager);
    expect(store.accessRight.disablePriceButton).toBe(false);
    store.numpadMode = "price";
    store.setCashier(cashier);
    expect(store.accessRight.disablePriceButton).toBe(true);
    expect(store.numpadMode).toBe("quantity");

    store.config.restrict_price_control = false;
    store.setCashier(cashier);
    expect(store.accessRight.disablePriceButton).toBe(false);
    store.numpadMode = "price";
    store.setCashier(restrictive);
    expect(store.accessRight.disablePriceButton).toBe(true);
    expect(store.numpadMode).toBe("quantity");
});
test("_getConnectedCashier", async () => {
    const store = await setupPosEnv();
    expect(store.accessRight._getConnectedCashier().id).toBe(2);
});
test("selectCashier does not list the cashier of a trusted config's order", async () => {
    const store = await setupPosEnv();
    store.setCashier(store.models["hr.employee"].get(2));
    const trustedConfigId = MockServer.env["pos.config"].create({});
    const trustedEmployeeId = MockServer.env["hr.employee"].create({ name: "Trusted Employee" });
    MockServer.env["pos.order"].create({
        config_id: trustedConfigId,
        employee_id: trustedEmployeeId,
        state: "draft",
    });
    await store.deviceSync.readDataFromServer();
    await mountWithCleanup(MainComponentsContainer);

    store.selectCashier(false, true, true);
    await waitFor(".o_dialog");
    expect(queryAllTexts("button.cashier-selection-item .fw-bold")).toEqual([
        "A Little Guy",
        "Employee1",
        "Employee2",
        "Supervised Employee",
    ]);
});
test("selectCashier with a shared PIN asks the PIN of a picked employee it does not match", async () => {
    // Employee1 gets the PIN of Employee2
    shareEmployeePin(6, 3);
    const store = await setupPosEnv();
    store.accessRight.resetCashier();
    patchWithCleanup(store.accessRight, {
        async checkPin(employee) {
            expect.step(`checkPin ${employee.name}`);
            return true;
        },
    });
    await mountWithCleanup(MainComponentsContainer);

    let selection = store.selectCashier("5678", true);
    await contains("button.cashier-selection-item:contains('Employee1')").click();
    expect((await selection).name).toBe("Employee1");
    expect.verifySteps([]);

    store.accessRight.resetCashier();
    selection = store.selectCashier("5678", true);
    await contains("button.cashier-selection-item:contains('Administrator')").click();
    expect((await selection).name).toBe("Administrator");
    expect.verifySteps(["checkPin Administrator"]);
});

test("shouldShowOpeningControl", async () => {
    const store = await setupPosEnv();
    store.models["pos.session"].getFirst().state = "opening_control";
    const emp = store.models["hr.employee"].get(2);
    store.setCashier(emp);
    store.accessRight.hasLoggedIn.set(true);
    expect(store.shouldShowOpeningControl()).toBe(true);
});
test("hasProductCreationAccess", async () => {
    const store = await setupPosEnv();
    const admin = store.models["hr.employee"].get(2);
    store.setCashier(admin);
    expect(await store.accessRight.hasProductCreationAccess).toBe(true);
    const emp = store.models["hr.employee"].get(3);
    store.setCashier(emp);
    expect(await store.accessRight.hasProductCreationAccess).toBe(false);
    const restrictive = store.models["hr.employee"].get(4);
    store.setCashier(restrictive);
    expect(await store.accessRight.hasProductCreationAccess).toBe(false);
    const supervised = store.models["hr.employee"].get(5);
    store.setCashier(supervised);
    expect(await store.accessRight.hasProductCreationAccess).toBe(false);
});
test("addLineToCurrentOrder", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const admin = store.models["hr.employee"].get(2);
    store.setCashier(admin);
    const product_id = store.models["product.product"].get(5);
    const result = await store.addLineToCurrentOrder({
        product_id: product_id,
        product_tmpl_id: product_id.product_tmpl_id,
    });
    expect(result.order_id.employee_id.id).toBe(2);
});
test("handleUrlParams prevents unauthorized access when POS is locked with pos_hr", async () => {
    const store = await setupPosEnv();
    store.config.module_pos_hr = true;
    odoo.from_backend = false;

    store.accessRight.resetCashier();
    expect(store.accessRight.cashier).toBe(false);
    expect(store.config.module_pos_hr).toBe(true);
    store.router.currentScreen.set("ProductScreen");
    store.router.currentScreenParams.set({});

    let navigateCalledWithLoginScreen = false;
    patch(store.router, {
        navigate(routeName, routeParams) {
            if (routeName === "LoginScreen") {
                navigateCalledWithLoginScreen = true;
            }
            return super.navigate(routeName, routeParams);
        },
    });

    await store.handleUrlParams();
    expect(navigateCalledWithLoginScreen).toBe(true);
});

test("keybordInputRights", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const product = store.models["product.template"].get(5);
    const line = await store.addLineToOrder(
        {
            product_tmpl_id: product,
            qty: 3,
            note: '[{"text":"Test 1","colorIndex":0},{"text":"Test 2","colorIndex":0}]',
        },
        order
    );
    expect(line.qty).toBe(3);
    const emp = store.models["hr.employee"].get(4);
    store.setCashier(emp);

    const orderSummary = await mountWithCleanup(OrderSummary, { props: {} });
    orderSummary.numberBuffer._handleInput("-");
    expect(line.qty).toBe(3);
    const cashier = store.models["hr.employee"].get(3);
    store.setCashier(cashier);
    orderSummary.numberBuffer._handleInput("-");
    expect(line.qty).toBe(-3);
});

test("validateOrder", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    store.validateOrder();
    const order = store.getOrder();
    expect(order.employee_id.id).toBe(2);
});

test("hasProductCreationAccessWithAdmin", async () => {
    const store = await setupPosEnv();
    const admin = store.models["hr.employee"].get(2);
    store.setCashier(admin);
    expect(store.accessRight.hasProductCreationAccess).toBe(true);
});

test("hasProductCreationAccessWithNonAdmin", async () => {
    const store = await setupPosEnv();
    const cashier = store.models["hr.employee"].get(3);
    store.setCashier(cashier);
    expect(store.accessRight.hasProductCreationAccess).toBe(false);
    const restrictive = store.models["hr.employee"].get(4);
    store.setCashier(restrictive);
    expect(store.accessRight.hasProductCreationAccess).toBe(false);
    const supervised = store.models["hr.employee"].get(4);
    store.setCashier(supervised);
    expect(store.accessRight.hasProductCreationAccess).toBe(false);
});

test("setCashier reloads the page when the session has been deleted", async () => {
    const store = await setupPosEnv();
    patch(location, {
        reload: () => expect.step("reload"),
    });
    onRpc("pos.session", "write", () => {
        throw makeServerError({ type: "MissingError" });
    });
    onRpc("pos.session", "search_count", () => 0);

    store.setCashier(store.models["hr.employee"].get(3));

    await expect.waitForSteps(["reload"]);
});

test("setCashier writes the cashier on the session", async () => {
    const store = await setupPosEnv();
    onRpc("pos.session", "write", ({ args }) => {
        expect.step(args[1].employee_id);
    });
    store.setCashier(store.models["hr.employee"].get(3));
    store.setCashier(store.models["hr.employee"].get(4));
    await expect.waitForSteps([3, 4]);
});
