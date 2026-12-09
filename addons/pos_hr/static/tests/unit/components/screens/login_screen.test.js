import { test, expect } from "@odoo/hoot";
import { animationFrame, press, waitFor } from "@odoo/hoot-dom";
import { contains, patchWithCleanup, serverState } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as Utils from "@pos_hr/../tests/unit/ui_utils";
import { HrEmployee } from "@pos_hr/../tests/unit/data/hr_employee.data";

definePosModels();

const PIN_INPUT = ".login-overlay .screen-login input";
const SELECTED_CASHIER = ".login-overlay .select-cashier .o_pos_hr_selected_cashier";

async function clickPinPadBackspace() {
    await contains(".login-overlay .o_pos_hr_pin_pad button[value='⌫']").click();
    await animationFrame();
}

async function pickCashierFromBackend(name) {
    await Utils.clickBackend();
    await waitFor(".modal .cashier-selection-item");
    await Utils.selectCashierInPopup(name);
}

// Mounts the login screen for the given logged-in user, with `closePos` replaced by a step.
async function setupBackendTest(userId) {
    serverState.userId = userId;
    const store = await Utils.setupAndMountPosHrApp();
    patchWithCleanup(store, { closePos: () => expect.step("closePos") });
    return store;
}

test("pin pad and keyboard: a wrong pin is rejected, then the cashier logs in", async () => {
    const store = await Utils.setupAndMountPosHrApp();
    expect(".login-overlay .o_pos_hr_pin_pad").toHaveCount(1);
    expect(".login-overlay .open-register-btn").toHaveCount(0);
    expect(".login-overlay .select-logout").toHaveText("Backend");
    expect(".login-overlay .o_pos_hr_pin_confirm").not.toBeEnabled();

    await Utils.enterLoginPin("9999");
    expect(Utils.loginPinValue()).toBe("••••");
    expect(".login-overlay .o_pos_hr_pin_confirm").toBeEnabled();
    await Utils.confirmLoginPin();
    expect(Utils.loginPinValue()).toBe("");
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect(store.accessRight.loggedCashier).toBeEmpty();

    await Utils.enterLoginPin("5");
    expect(PIN_INPUT).not.toHaveClass("is-invalid");
    await clickPinPadBackspace();
    expect(Utils.loginPinValue()).toBe("");

    // The physical keyboard ignores letters, and Enter confirms
    await contains(PIN_INPUT).fill("56a78", { confirm: false });
    expect(Utils.loginPinValue()).toBe("••••");
    await press("Enter");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee2");
});

test("cashier list: a cashier with a pin is asked for it, one without pin logs in", async () => {
    const store = await Utils.setupAndMountPosHrApp();
    await Utils.clickLoginButton();
    await Utils.selectCashierInPopup("Employee2");
    expect(".modal").toHaveCount(0);
    expect(SELECTED_CASHIER).toHaveText("Employee2");
    expect(PIN_INPUT).toHaveClass("border-primary");

    // Backspace on an empty pad clears the selected cashier, from the keyboard or the pad
    await press("Backspace");
    await animationFrame();
    expect(SELECTED_CASHIER).toHaveCount(0);
    expect(".login-overlay .select-cashier .oi").toHaveCount(1);

    await Utils.clickLoginButton();
    await Utils.selectCashierInPopup("Employee2");
    await Utils.enterLoginPin("1234");
    await Utils.confirmLoginPin();
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect(store.accessRight.loggedCashier).toBeEmpty();
    await clickPinPadBackspace();
    expect(SELECTED_CASHIER).toHaveCount(0);

    await Utils.clickLoginButton();
    await Utils.selectCashierInPopup("Employee1");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee1");
});

test("shared pin: the cashier picked from the list must own the pin", async () => {
    // Employee1 gets the PIN of Employee2
    patchWithCleanup(HrEmployee.prototype, {
        _load_pos_data_read(records) {
            const employees = super._load_pos_data_read(records);
            const employee2 = employees.find((employee) => employee.id === 6);
            employees.find((employee) => employee.id === 3)._pin = employee2._pin;
            return employees;
        },
    });
    const store = await Utils.setupAndMountPosHrApp();

    // Not one of the employees with this PIN: their own PIN is asked
    await Utils.enterLoginPin("5678");
    await Utils.confirmLoginPin();
    await waitFor(".modal .cashier-selection-item");
    await Utils.selectCashierInPopup("Administrator");
    expect(".modal").toHaveCount(0);
    expect(SELECTED_CASHIER).toHaveText("Administrator");
    expect(Utils.loginPinValue()).toBe("");
    await Utils.enterLoginPin("5678");
    await Utils.confirmLoginPin();
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect(store.accessRight.loggedCashier).toBeEmpty();

    // One of the employees with this PIN: logged in
    await clickPinPadBackspace();
    await Utils.enterLoginPin("5678");
    await Utils.confirmLoginPin();
    await waitFor(".modal .cashier-selection-item");
    await Utils.selectCashierInPopup("Employee1");
    await waitFor(".product-screen");
    expect(store.accessRight.loggedCashier.name).toBe("Employee1");
});

test("backend: only the typed PIN of the employee linked to the user lets in", async () => {
    await setupBackendTest(2);

    // PIN of an employee not linked to the user: refused
    await Utils.enterLoginPin("5678");
    await Utils.clickBackend();
    expect(Utils.loginPinValue()).toBe("");
    expect(PIN_INPUT).not.toHaveClass("is-invalid");

    // Wrong PIN: rejected
    await Utils.enterLoginPin("9999");
    await Utils.clickBackend();
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect.verifySteps([]);

    // PIN of the linked employee: access granted
    await Utils.enterLoginPin("1234");
    await Utils.clickBackend();
    expect.verifySteps(["closePos"]);
});

test("backend: a cashier with a pin picked from the list is asked it only if linked", async () => {
    const store = await setupBackendTest(2);

    // Picked from the list, with a PIN but not linked to the user: refused without asking it
    await pickCashierFromBackend("Employee2");
    expect(".modal").toHaveCount(0);
    expect(SELECTED_CASHIER).toHaveCount(0);
    expect.verifySteps([]);

    // Picked from the list, linked to the user: their PIN is asked on the card
    await pickCashierFromBackend("Administrator");
    expect(SELECTED_CASHIER).toHaveText("Administrator");
    await Utils.clickBackend();
    expect(".modal").toHaveCount(0);
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect.verifySteps([]);

    // Confirming that PIN continues to the Backend instead of logging in
    await Utils.enterLoginPin("9999");
    await Utils.confirmLoginPin();
    expect(PIN_INPUT).toHaveClass("is-invalid");
    expect.verifySteps([]);
    await Utils.enterLoginPin("1234");
    await press("Enter");
    await animationFrame();
    expect(Utils.loginScreenIsShown()).toBe(true);
    expect(store.accessRight.loggedCashier).toBeEmpty();
    expect.verifySteps(["closePos"]);
});

test("backend: a cashier without pin picked from the list is checked right away", async () => {
    await setupBackendTest(3);

    // Not linked to the user: refused
    await pickCashierFromBackend("A Little Guy");
    expect(Utils.loginScreenIsShown()).toBe(true);
    expect(SELECTED_CASHIER).toHaveCount(0);
    expect.verifySteps([]);

    // Linked to the user: access granted
    await pickCashierFromBackend("Employee1");
    expect.verifySteps(["closePos"]);
});
