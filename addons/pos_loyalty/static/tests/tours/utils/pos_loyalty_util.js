import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as TextInputPopup from "@point_of_sale/../tests/generic_helpers/text_input_popup_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";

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
export function pointsAwardedAre(points_str) {
    return [
        {
            content: "loyalty points awarded " + points_str,
            trigger: '.loyalty-points-won:contains("' + points_str + '")',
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
