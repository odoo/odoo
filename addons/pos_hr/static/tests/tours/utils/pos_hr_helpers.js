import * as CashierSelectionPopup from "@pos_hr/../tests/tours/utils/cashier_selection_popup_util";

import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as NumberPopup from "@point_of_sale/../tests/generic_helpers/number_popup_util";
import { negate } from "@point_of_sale/../tests/generic_helpers/utils";

export function clickLoginButton() {
    return [
        {
            content: "click login button",
            trigger: ".login-overlay .select-cashier",
            run: "click",
        },
    ];
}
export function clickCashierName() {
    return [
        {
            content: "click cashier name",
            trigger: ".cashier-name",
            run: "click",
        },
    ];
}
export function loginScreenIsShown() {
    return [
        {
            content: "login screen is shown",
            trigger: ".login-overlay .screen-login",
        },
    ];
}
export function loginScreenIsNotShown() {
    return [
        {
            content: "login screen is not shown",
            trigger: negate(".login-overlay .screen-login"),
        },
    ];
}
export function login(name, pin) {
    return [
        ...clickLoginButton(),
        ...CashierSelectionPopup.has(name, { run: "click" }),
        ...(pin ? [...enterLoginPin(pin), ...confirmLoginPin()] : []),
    ];
}
export function enterPin(pin) {
    return [
        ...NumberPopup.enterValue(pin, false),
        ...NumberPopup.isShown("••••"),
        Dialog.confirm(),
    ];
}
export function enterLoginPin(pin) {
    return pin.split("").map((digit) => ({
        content: `click ${digit} on the login pin pad`,
        trigger: `.login-overlay .o_pos_hr_pin_pad button[value='${digit}']`,
        run: "click",
    }));
}
export function confirmLoginPin() {
    return [
        {
            content: "confirm the login pin",
            trigger: ".login-overlay .o_pos_hr_pin_confirm:enabled",
            run: "click",
        },
    ];
}
export function clickLockButton() {
    return {
        content: "Click on the menu button",
        trigger: ".pos-rightheader i[data-icon='lock_open']",
        run: "click",
    };
}

export function refreshPage() {
    return [
        {
            trigger: ".pos",
            run: () => {
                window.location.reload();
            },
            expectUnloadPage: true,
        },
    ];
}
