import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as NumberPopup from "@point_of_sale/../tests/generic_helpers/number_popup_util";

export function clickPercentTip(percent) {
    return [
        {
            trigger: `.tip-screen .percentage:contains("${percent}")`,
            run: "click",
        },
    ];
}
export function clickNoTip() {
    return [
        {
            trigger: `.tip-screen button.no-tip`,
            run: "click",
        },
    ];
}
export function setCustomTip(amount) {
    return [
        {
            trigger: `.tip-screen .custom-amount-form input`,
            run: "click",
        },
        ...NumberPopup.enterValue(String(amount)),
        Dialog.confirm(),
    ];
}
export function clickSettle() {
    return [
        {
            trigger: `.button.highlight.next`,
            run: "click",
        },
    ];
}

export function isShown() {
    return [
        {
            trigger: ".pos .tip-screen",
        },
    ];
}
export function totalAmountIs(amount) {
    return [
        {
            trigger: `.tip-screen .total-amount:contains("${amount}")`,
        },
    ];
}
export function percentAmountIs(percent, amount) {
    return [
        {
            trigger: `.tip-screen .percentage:contains("${percent}") ~ .amount:contains("${amount}")`,
        },
    ];
}
export function inputAmountIs(amount) {
    return [
        {
            trigger: `.tip-screen .custom-amount-form input[data-amount="${amount}"]`,
        },
    ];
}
