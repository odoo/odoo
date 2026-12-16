import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as TextInputPopup from "@point_of_sale/../tests/generic_helpers/text_input_popup_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as PartnerList from "@point_of_sale/../tests/pos/tours/utils/partner_list_util";

export function selectRewardLine(rewardName) {
    return [
        ...Order.hasLine({
            withClass: ".fst-italic",
            withoutClass: ".selected",
            run: "click",
            productName: rewardName,
        }),
        ...Order.hasLine({
            withClass: ".selected.fst-italic",
            productName: rewardName,
        }),
    ];
}
export function enterCode(code) {
    return [
        ...ProductScreen.clickControlButton("Enter Code"),
        TextInputPopup.inputText(code),
        Dialog.confirm(),
    ];
}
export function claimReward(rewardName) {
    return [
        ...ProductScreen.clickControlButton("Reward"),
        {
            // There should be description because a program always has a name.
            trigger: ".selection-item span:nth-child(2)",
        },
        {
            content: "select reward",
            trigger: `.selection-item:contains("${rewardName}")`,
            run: "click",
        },
    ];
}
export function unselectPartner() {
    return [{ trigger: ".unselect-tag", run: "click" }];
}
export function clickDiscountButton() {
    return [
        ...ProductScreen.clickControlButtonMore(),
        {
            content: "click discount button",
            trigger: ".js_discount",
            run: "click",
        },
    ];
}
export function hasRewardLine(rewardName, amount, qty) {
    return Order.hasLine({
        withClass: ".fst-italic",
        productName: rewardName,
        price: amount,
        quantity: qty,
    });
}
export function doesNotHaveRewardLine(rewardName) {
    return Order.doesNotHaveLine({
        withClass: ".fst-italic",
        productName: rewardName,
    });
}
export function orderTotalIs(total_str) {
    return [...Order.hasTotal(total_str)];
}
export function isRewardButtonHighlighted(isHighlighted, closeModal = true) {
    const steps = [
        ...ProductScreen.clickControlButtonMore(),
        Dialog.is({ title: "Actions" }),
        {
            trigger: isHighlighted
                ? '.control-buttons button.active:contains("Reward")'
                : '.control-buttons button.disabled:contains("Reward")',
        },
    ];
    if (closeModal) {
        steps.push(Dialog.cancel({ title: "actions" }));
        steps.push(Dialog.isNot());
    }
    return steps;
}
export function eWalletButtonState({ highlighted, text = "eWallet", click = false }) {
    const step = {
        trigger: highlighted
            ? `.control-buttons button.highlight:contains("${text}")`
            : `.control-buttons button.disabled:contains("${text}")`,
    };
    if (click) {
        step.run = "click";
    }
    const steps = [...ProductScreen.clickControlButtonMore(), step];
    if (!click) {
        steps.push({
            //Previous step is just a check. No need to keep modal openened
            trigger: ".modal header .btn-close",
            run: "click",
        });
    }
    return steps;
}
export function customerIs(name) {
    return [
        {
            trigger: `.product-screen .set-partner:contains("${name}")`,
        },
    ];
}
export function isPointsDisplayed(isDisplayed) {
    return [
        {
            trigger: isDisplayed
                ? ".loyalty-points-title"
                : "body:not(:has(.loyalty-points-title))",
        },
    ];
}
export function pointsAwardedAre(points_str) {
    return [
        {
            content: "loyalty points awarded " + points_str,
            trigger: '.loyalty-points-won:contains("' + points_str + '")',
        },
    ];
}
export function pointsTotalIs(points_str) {
    return [
        {
            content: "loyalty points total " + points_str,
            trigger: '.loyalty-points-total:contains("' + points_str + '")',
        },
    ];
}
export function finalizeOrder(paymentMethod, amount) {
    return [
        ...ProductScreen.clickPayButton(),
        ...PaymentScreen.clickPaymentMethod(paymentMethod),
        ...PaymentScreen.clickNumpad([...amount].join(" ")),
        ...PaymentScreen.clickValidate(),
        ...FeedbackScreen.isShown(),
        ...FeedbackScreen.clickNextOrder(),
    ];
}
export function removeRewardLine(name) {
    return [selectRewardLine(name), ProductScreen.clickNumpad("⌫")].flat();
}

export function useExistingLoyaltyCard(code, valid = true) {
    const steps = [
        {
            trigger: `a:contains("Sell physical gift card?")`,
            run: "click",
        },
        {
            content: `Input code '${code}'`,
            trigger: `input[id="code"]`,
            run: `edit ${code}`,
        },
        {
            content: "Not loading",
            trigger: `.modal:not(:has(.gift-card-loading))`,
        },
    ];

    if (!valid) {
        steps.push(Dialog.proceed({ title: "invalid gift card code", button: "Ok" }));
        steps.push(Dialog.cancel({ title: "sell/manage physical gift card" }));
        steps.push({
            trigger: `a:contains("Sell physical gift card?")`,
        });
    } else {
        steps.push(...Chrome.waitRequest());
        steps.push(Dialog.proceed({ button: "add existing gift card" }));
    }

    return steps;
}

export function createManualGiftCard(code, amount, date = false) {
    const steps = [
        {
            trigger: `a:contains("Sell physical gift card?")`,
            run: "click",
        },
        {
            content: `Input code '${code}'`,
            trigger: `input[id="code"]`,
            run: `edit ${code}`,
        },
        {
            content: "Editing the code involves verifications",
            trigger: `.modal:has(.gift-card-loading)`,
        },
        {
            trigger: `.modal input[id="code"]:value(${code})`,
        },
        {
            content: `Input amount '${amount}'`,
            trigger: `input[id="amount"]`,
            run: `edit ${amount}`,
        },
    ];
    if (date !== false) {
        steps.push({
            content: `Input date '${date}'`,
            trigger: `.modal input.o_datetime_input.cursor-pointer.form-control.form-control-lg`,
            run: `edit ${date}`,
        });
    }
    steps.push({
        trigger: `.btn-primary:contains("Add Balance")`,
        run: "click",
    });
    return steps;
}

export function clickGiftCardProgram(name) {
    return [
        {
            content: `Click gift card program '${name}'`,
            trigger: `button.selection-item:has(span:contains("${name}"))`,
            run: "click",
        },
    ];
}

export function clickPhysicalGiftCard(code = "Sell physical gift card?") {
    return [
        {
            trigger: `ul.info-list .text-wrap:contains("${code}")`,
            run: "click",
        },
    ];
}

export function checkPartnerPoints(name, points) {
    return [
        ...ProductScreen.clickPartnerButton(),
        {
            content: `Check '${name}' has ${points} Reward Points`,
            trigger: `.partner-list .partner-line:contains(${name}) .partner-line-balance:contains(${points} Reward Point(s))`,
        },
    ];
}

export function isMoreControlButtonActive(active) {
    return {
        content: "More control button is " + (active ? "active" : "not active"),
        trigger: active
            ? ".control-buttons .more-btn.active"
            : ".control-buttons:not(:has(.more-btn.active))",
    };
}

export function payWithLoyaltyCardCode(paymentMethod, code) {
    return [
        ...PaymentScreen.clickPaymentMethod(paymentMethod),
        {
            content: `Input card code '${code}'`,
            trigger: ".modal input[name='loyalty_card_code']",
            run: `edit ${code}`,
        },
        {
            content: "Apply the card code",
            trigger: ".modal button[name='apply_loyalty_card_code']",
            run: "click",
        },
    ];
}

export function chooseCustomerOfLoyaltyCards(name) {
    return [
        {
            content: "Choose the customer whose eWallets to list",
            trigger: ".modal button[name='choose_customer']",
            run: "click",
        },
        PartnerList.clickPartner(name),
    ];
}

export function paymentScreenCustomerIs(name) {
    return [
        {
            content: `The customer of the order is ${name}`,
            trigger: `button.partner-button .partner-name:contains("${name}")`,
        },
    ];
}

export function useLoyaltyCardWithBalance(balance) {
    return [
        {
            content: `Use the eWallet with a balance of ${balance}`,
            trigger: `.modal tr:has(td:contains("${balance}")) button[name='use_loyalty_card']`,
            run: "click",
        },
    ];
}

export function loyaltyCardPaymentErrorIs(error) {
    return [
        {
            content: `Card payment error is '${error}'`,
            trigger: `.modal .alert-danger:contains("${error}")`,
        },
    ];
}

export function discardLoyaltyCardPayment() {
    return [
        {
            content: "Discard the card payment popup",
            trigger: ".modal button[name='discard']",
            run: "click",
        },
    ];
}

export function validatePayment() {
    return [
        ...PaymentScreen.clickValidate(),
        ...FeedbackScreen.isShown(),
        ...FeedbackScreen.clickNextOrder(),
    ];
}
