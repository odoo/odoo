/* global Sha1 */

import { expect, test } from "@odoo/hoot";
import { animationFrame, waitFor, waitForNone, waitUntil } from "@odoo/hoot-dom";
import { contains, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { createTestProduct } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PosConfig } from "@point_of_sale/../tests/unit/data/pos_config.data";
import { HrEmployee } from "@pos_hr/../tests/unit/data/hr_employee.data";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as HrUiUtils from "@pos_hr/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...HrUiUtils };

definePosModels();

/**
 * User 2 opened the session. The two test managers are only listed after "More...".
 */
function setupBackendCashiers() {
    const pins = { 3: "2580", 7: "5651", 8: "5652" };
    // Manager linked to another user than the one that opened the session
    HrEmployee._records.find((employee) => employee.id === 2).user_id = 3;
    HrEmployee._records.push(
        { id: 7, name: "Test Manager 1", user_id: 2 },
        { id: 8, name: "Test Manager 2" }
    );
    for (const config of PosConfig._records) {
        config.manager_employee_ids = [2, 7, 8];
    }
    patch(HrEmployee.prototype, {
        _load_pos_data_read(records) {
            const employees = super._load_pos_data_read(records);
            for (const employee of employees) {
                employee._pin = pins[employee.id] ? Sha1.hash(pins[employee.id]) : false;
            }
            return employees;
        },
    });
}

test("PosHrTour: wrong pin, cashier rights and per-employee orders", async () => {
    const store = await Utils.setupAndMountPosHrApp();
    createTestProduct(store, { id: 9100, name: "Untaxed Product", price: 100, taxes_id: [] });

    expect(Utils.loginScreenIsShown()).toBe(true);
    await Utils.clickOpenRegister();
    expect(Utils.loginScreenIsShown()).toBe(true);

    await Utils.clickLoginButton();
    expect(Utils.cashierSelectionHas("Administrator")).toBe(true);
    expect(Utils.cashierSelectionHas("Employee1")).toBe(true);
    expect(Utils.cashierSelectionHas("Employee2")).toBe(true);

    await Utils.selectCashierInPopup("Employee2");
    await waitFor(".modal .pos-number-popup");
    await Utils.enterPinDigits("56");
    expect(Utils.pinPopupValue()).toBe("••");
    await Utils.enterPinDigits("70");
    expect(Utils.pinPopupValue()).toBe("••••");
    await Utils.confirmPinPopup();

    expect(Utils.loginScreenIsShown()).toBe(true);
    expect(store.accessRight.loggedCashier).toBeEmpty();

    await Utils.login("Employee2", "5678");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee2");

    await Utils.switchCashier("Administrator", "1234");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Administrator");
    await Utils.openMenu();
    expect(Utils.hasMenuOption("Create Product")).toBe(true);
    await Utils.closeMenu();

    await Utils.switchCashier("Employee1");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee1");
    await Utils.openMenu();
    expect(Utils.hasMenuOption("Create Product")).toBe(false);
    await Utils.closeMenu();

    await Utils.clickDisplayedProduct("TEST");
    expect(store.getOrder().employee_id.name).toBe("Employee1");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    if (!Utils.isMobile()) {
        expect(Utils.ticketRowContains(1, "Employee1")).toBe(true);
    }
    await Utils.clickRegister();
    await waitFor(".product-screen");

    await Utils.clickLockButton();
    expect(Utils.loginScreenIsShown()).toBe(true);
    await Utils.login("Employee2", "5678");
    await waitFor(".product-screen");

    await Utils.createFloatingOrder();
    await Utils.clickDisplayedProduct("TEST");
    expect(store.getOrder().employee_id.name).toBe("Employee2");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    if (!Utils.isMobile()) {
        expect(Utils.ticketRowContains(1, "Employee1")).toBe(true);
        expect(Utils.ticketRowContains(2, "Employee2")).toBe(true);
    }
    await Utils.clickRegister();
    await waitFor(".product-screen");

    await Utils.openMenu();
    expect(Utils.hasMenuOption("Cash In/Out")).toBe(true);
    await Utils.clickMenuOption("Cash In/Out");
    await waitFor(".modal");
    await Utils.cancelDialog();

    await Utils.switchCashier("Administrator", "1234");
    await waitFor(".product-screen");
    await Utils.createFloatingOrder();
    await Utils.clickDisplayedProduct("Untaxed Product");
    await Utils.clickNumpadButtons("Price", 8, "Qty");
    expect(store.getOrder().lines[0].price_unit).toBe(8);
    expect(Utils.getOrderTotal()).toInclude("8.00");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    if (!Utils.isMobile()) {
        expect(Utils.ticketRowContains(1, "Employee1")).toBe(true);
        expect(Utils.ticketRowContains(2, "Employee2")).toBe(true);
        expect(Utils.ticketRowContains(3, "Administrator")).toBe(true);
    }
    await Utils.clickRegister();
    await waitFor(".product-screen");

    await Utils.openMenu();
    expect(Utils.hasMenuOption("Close Register")).toBe(true);
    await Utils.clickMenuOption("Close Register");
    await waitFor(".modal .close-pos-popup");
    expect(document.querySelector(".modal .modal-header").textContent).toInclude(
        "Closing Register"
    );
});

test("CashierCanSeeProductInfo: product info opens and closes for the admin cashier", async () => {
    const store = await Utils.setupAndMountPosHrApp();

    await Utils.login("Administrator", "1234");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Administrator");

    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickControlButton("Info");
    await waitFor(".modal .product-info-popup");

    await contains('.modal .btn-primary:contains("Close")').click();
    await animationFrame();
    expect(".modal").toHaveCount(0);
});

test("test_cashier_user_can_change_price: unrestricted price control lets a cashier set a price", async () => {
    const store = await Utils.setupAndMountPosHrApp({ restrict_price_control: false });
    createTestProduct(store, { id: 9100, name: "Untaxed Product", price: 100, taxes_id: [] });

    await Utils.login("Employee2", "5678");
    await waitFor(".product-screen");

    await Utils.clickDisplayedProduct("Untaxed Product");
    await Utils.ensurePane("cart");
    expect('.numpad button:contains("Price")').not.toHaveAttribute("disabled");
    await Utils.clickNumpadButtons("Price", 10, "Qty");
    expect(store.getOrder().lines[0].price_unit).toBe(10);
    expect(Utils.getOrderTotal()).toInclude("10.00");
    expect(".modal").toHaveCount(0);
});

test("a restrictive employee gets no Price numpad button", async () => {
    const store = await Utils.setupAndMountPosHrApp();
    createTestProduct(store, { id: 9100, name: "Untaxed Product", price: 100, taxes_id: [] });

    await Utils.login("Administrator", "1234");
    await waitFor(".product-screen");
    await Utils.clickDisplayedProduct("Untaxed Product");
    await Utils.ensurePane("cart");
    expect('.numpad button:contains("Price")').not.toHaveAttribute("disabled");

    await Utils.switchCashier("A Little Guy");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier._role).toBe("restrictive");
    expect(store.accessRight.disablePriceButton).toBe(true);
    if (!Utils.isMobile()) {
        expect('.numpad button:contains("Price")').toHaveAttribute("disabled");
    }
    expect(store.getOrder().lines[0].price_unit).toBe(100);
});

test("test_restrictive_employee_refund: refund pads are hidden for a restrictive employee", async () => {
    const store = await Utils.setupAndMountPosHrApp();

    await Utils.login("Administrator", "1234");
    await waitFor(".product-screen");
    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await waitFor(".payment-screen");
    await Utils.clickPaymentMethod("Card");
    await Utils.clickValidatePayment();
    await waitFor(".feedback-screen");
    await Utils.clickNextOrder();
    await waitFor(".product-screen");

    await Utils.switchCashier("A Little Guy");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier._role).toBe("restrictive");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await Utils.selectTicketFilter("Paid");
    await Utils.selectTicketOrder("001");
    await Utils.ensureTicketPane("cart");
    expect(".ticket-screen .subpads").toHaveCount(0);

    await Utils.clickRegister();
    await waitFor(".product-screen");
    await Utils.switchCashier("Administrator", "1234");
    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await Utils.selectTicketFilter("Paid");
    await Utils.selectTicketOrder("001");
    await Utils.ensureTicketPane("cart");
    expect(".ticket-screen .subpads").toHaveCount(1);
});

test("test_cost_and_margin_visibility: financials hidden only for a restrictive employee", async () => {
    const store = await Utils.setupAndMountPosHrApp({
        is_margins_costs_accessible_to_every_user: true,
    });

    await Utils.login("Administrator", "1234");
    await waitFor(".product-screen");
    await Utils.clickDisplayedProduct("TEST");

    await Utils.clickControlButton("Info");
    await waitFor(".modal .product-info-popup");
    expect(".modal .financials-order").toHaveCount(1);
    await contains('.modal .btn-primary:contains("Close")').click();
    await animationFrame();

    await Utils.switchCashier("Employee2", "5678");
    await Utils.selectOrderlineIfNeeded(store, "TEST");
    await Utils.clickControlButton("Info");
    await waitFor(".modal .product-info-popup");
    expect(".modal .financials-order").toHaveCount(1);
    await contains('.modal .btn-primary:contains("Close")').click();
    await animationFrame();

    await Utils.switchCashier("A Little Guy");
    expect(store.accessRight.loggedCashier._role).toBe("restrictive");
    await Utils.selectOrderlineIfNeeded(store, "TEST");
    await Utils.clickControlButton("Info");
    await waitFor(".modal .product-info-popup");
    expect(".modal .financials-order").toHaveCount(0);
});

test("test_scan_employee_barcode_with_pos_hr_disabled: scanning a cashier badge is a no-op", async () => {
    patchWithCleanup(session, { nomenclature_id: 1 });
    const store = await Utils.setupAndMountPosHrApp({ module_pos_hr: false });

    await Utils.clickOpenRegister();
    await waitFor(".product-screen");

    await Utils.scanBarcode("041123");
    await waitFor(".product-screen");
    expect(store.getOrder().lines).toHaveLength(0);
});

test("test_switch_cashier_with_badge: scanning a badge switches the cashier", async () => {
    patchWithCleanup(session, { nomenclature_id: 1 });
    const store = await Utils.setupAndMountPosHrApp();

    expect(Utils.loginScreenIsShown()).toBe(true);
    await Utils.scanBarcode("041222");
    await Utils.enterPin("5678");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee2");

    createTestProduct(store, { id: 9101, name: "Wall Shelf Unit", barcode: "0123456789" });
    await animationFrame();
    await Utils.scanBarcode("0123456789");
    expect(Utils.hasOrderline({ productName: "Wall Shelf Unit" })).toBe(true);

    await Utils.clickDisplayedProduct("TEST");
    expect(store.getOrder().employee_id.name).toBe("Employee2");

    if (Utils.isMobile()) {
        await Utils.switchCashier("A Little Guy");
    } else {
        await Utils.scanBarcode("041333");
    }
    expect(store.accessRight.loggedCashier.name).toBe("A Little Guy");

    await Utils.createFloatingOrder();
    await Utils.clickDisplayedProduct("TEST");
    expect(store.getOrder().employee_id.name).toBe("A Little Guy");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    if (!Utils.isMobile()) {
        expect(Utils.ticketRowContains(1, "Employee2")).toBe(true);
        expect(Utils.ticketRowContains(2, "A Little Guy")).toBe(true);
    }
});

test("login screen: only the cashier linked to the connected user can go to the backend", async () => {
    setupBackendCashiers();
    const store = await Utils.setupAndMountPosHrApp();
    store.session.state = "opening_control";
    let redirected = false;
    patch(store, {
        redirectToBackend() {
            redirected = true;
        },
    });
    patch(store.notification, {
        add: (message, { type }) => expect.step(`notification ${type}`),
    });
    onRpc("pos.session", "delete_opening_control_session", () => {
        expect.step("delete_opening_control_session");
        return { status: "success" };
    });
    const goToBackendAs = async (name, pin) => {
        expect(".login-overlay .select-logout").toHaveText("Backend");
        await Utils.clickBackend();
        await waitFor(".modal .cashier-selection-item");
        await Utils.selectCashierInPopup(name);
        if (pin) {
            await Utils.enterPin(pin);
        }
    };
    const expectRefused = async (name, pin) => {
        await goToBackendAs(name, pin);
        await expect.waitForSteps(["notification danger"]);
        await waitForNone(".modal");
        expect(Utils.loginScreenIsShown()).toBe(true);
        expect(redirected).toBe(false);
    };

    // Connected user is the one that opened the session
    expect(store.session.user_id.id).toBe(2);
    store.user = store.models["res.users"].get(2);
    // Manager linked to another user
    await expectRefused("Administrator");
    // Cashier linked to another user
    await expectRefused("Employee1", "2580");
    // Cashier without user
    await expectRefused("Employee2");
    // Manager without user
    await expectRefused("Test Manager 2", "5652");

    // Manager that opened the session, but is not the connected user
    store.user = store.models["res.users"].get(3);
    await expectRefused("Test Manager 1", "5651");

    // Manager that opened the session and is the connected user
    store.user = store.models["res.users"].get(2);
    await goToBackendAs("Test Manager 1", "5651");
    await expect.waitForSteps(["delete_opening_control_session"]);
    await waitUntil(() => redirected);
});

test("menu: only the cashier linked to the connected user can go to the backend", async () => {
    setupBackendCashiers();
    const store = await Utils.setupAndMountPosHrApp();
    patch(store, { redirectToBackend: () => expect.step("redirectToBackend") });
    const expectBackendOption = async (visible) => {
        await waitFor(".product-screen");
        await Utils.openMenu();
        expect(Utils.hasMenuOption("Close Register")).toBe(true);
        expect(Utils.hasMenuOption("Backend")).toBe(visible);
        await Utils.closeMenu();
    };

    // Connected user is not the one that opened the session
    expect(store.session.user_id.id).toBe(2);
    patch(user, { userId: 3 });
    await Utils.login("Employee1", "2580");
    await expectBackendOption(true);
    await Utils.switchCashier("Test Manager 1", "5651");
    await expectBackendOption(false);

    // Connected user is the one that opened the session
    patch(user, { userId: 2 });
    // Manager linked to another user
    await Utils.switchCashier("Administrator");
    await expectBackendOption(false);
    // Cashier linked to another user
    await Utils.switchCashier("Employee1", "2580");
    await expectBackendOption(false);
    // Cashier without user
    await Utils.switchCashier("Employee2");
    await expectBackendOption(false);
    // Manager without user
    await Utils.switchCashier("Test Manager 2", "5652");
    await expectBackendOption(false);
    // Manager that opened the session
    await Utils.switchCashier("Test Manager 1", "5651");
    await expectBackendOption(true);

    await Utils.openMenu();
    await Utils.clickMenuOption("Backend");
    await expect.waitForSteps(["redirectToBackend"]);
});
