import * as Utils from "@pos_self_order/../tests/tours/utils/common";

/** Wait for the order sync of a code applied on the payment page (see syncingCode). */
export function waitSync() {
    return {
        content: "The order is synced",
        trigger: `.payment-page:not(:has(span:contains("Processing your order")))`,
    };
}

export function useGiftCard(code) {
    return [
        Utils.clickBtn("Gift Card"),
        {
            content: `Fill in gift card ${code}`,
            trigger: ".self_order_user_input_popup input",
            run: `edit ${code}`,
        },
        Utils.clickBtn("Validate"),
    ];
}

/**
 * @param {string} codeEnd the last characters of the card's code, as shown on the page
 * @param {string} amount
 */
export function checkGiftCard(codeEnd, amount) {
    return [
        {
            content: `Gift card ${codeEnd} pays ${amount}`,
            trigger: `.o_self_payment_card:contains("•••• ${codeEnd}"):contains("${amount}")`,
        },
        // The loader is shown from the scan: once the card is listed, wait for its sync
        waitSync(),
    ];
}

export function removeGiftCard(codeEnd) {
    return [
        {
            content: `Remove gift card ${codeEnd}`,
            trigger: `.o_self_payment_card:contains("•••• ${codeEnd}") button[title="Remove"]`,
            run: "click",
        },
        waitSync(),
    ];
}

export function checkNoGiftCard(codeEnd) {
    return {
        content: `Gift card ${codeEnd} isn't applied`,
        trigger: Utils.negate(`.o_self_payment_card:contains("•••• ${codeEnd}")`),
    };
}

export function checkAmountToPay(amount) {
    return {
        content: `Amount to pay is ${amount}`,
        trigger: `.total-amount:contains("${amount}")`,
    };
}
