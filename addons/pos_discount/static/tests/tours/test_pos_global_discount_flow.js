import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as TicketScreen from "@point_of_sale/../tests/pos/tours/utils/ticket_screen_util";
import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as NumberPopup from "@point_of_sale/../tests/generic_helpers/number_popup_util";
import { negateStep } from "@point_of_sale/../tests/generic_helpers/utils";
import { registry } from "@web/core/registry";

export function addDiscount(discount, type = "percent") {
    return [
        ProductScreen.clickControlButton("Discount"),
        NumberPopup.enterValue(discount),
        NumberPopup.clickType(type),
        NumberPopup.isShown(type === "percent" ? `${discount} %` : `$ ${discount}`),
        NumberPopup.hasTypeSelected(type),
        Dialog.confirm(),
    ];
}

registry.category("web_tour.tours").add("test_pos_global_discount_sell_and_refund", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Desk Pad", "1", "3"),
            Chrome.clickOrders(),
            Order.hasLine({
                withoutClass: ".selected",
                run: "click",
                productName: "Desk Pad",
                quantity: "1",
            }),
            // Check that the draft order's order line is not selected and not causing issues while
            // comparing the line to the discount line
            {
                content: "Manually trigger keyup event",
                trigger: ".ticket-screen",
                run: "press 9",
            },
            TicketScreen.loadSelectedOrder(),
            ProductScreen.clickControlButton("Discount"),
            NumberPopup.isShown("10 %"),
            NumberPopup.enterValue("5"),
            NumberPopup.isShown("5 %"),
            Dialog.confirm(),
            ProductScreen.selectedOrderlineHas("discount", 1, "-0.15"),
            ProductScreen.totalAmountIs("2.85"),
            // discount line should be removed directly
            ProductScreen.clickNumpad("⌫"),
            ProductScreen.totalAmountIs("3.00"),
            ProductScreen.clickControlButton("Discount"),
            NumberPopup.isShown("10 %"),
            NumberPopup.enterValue("5"),
            NumberPopup.isShown("5 %"),
            Dialog.confirm(),
            ProductScreen.selectedOrderlineHas("discount", 1, "-0.15"),
            ProductScreen.totalAmountIs("2.85"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
            ...ProductScreen.clickRefund(),
            TicketScreen.selectOrder("001"),
            ProductScreen.clickNumpad("1"),
            TicketScreen.toRefundTextContains("1"),
            ProductScreen.clickLine("discount"),
            Order.hasLine({
                withClass: ".selected",
                productName: "Discount",
                run: "click",
            }),
            Dialog.is({ body: "You cannot edit a discount line." }),
            Dialog.confirm("Ok"),
            //simulate the click to increase the qty
            Order.hasLine({
                withClass: ".selected",
                productName: "Discount",
                run: "click",
            }),
            Dialog.is({ body: "You cannot edit a discount line." }),
            Dialog.confirm("Ok"),
            negateStep(
                ...Order.hasLine({
                    withClass: ".selected",
                    productName: "Discount",
                    refundQty: "2",
                })
            ),
            TicketScreen.confirmRefund(),
            PaymentScreen.isShown(),
            PaymentScreen.clickBack(),
            ProductScreen.clickLine("discount"),
            ProductScreen.clickNumpad("1"),
            Dialog.is({ title: "Quantity update not allowed" }),
            Dialog.confirm(),
            ProductScreen.clickNumpad("⌫"),
            Dialog.is({ title: "Oh snap !" }),
            Dialog.confirm(),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_pos_global_discount_line_display", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Desk Pad", "1", "3"),
            ...addDiscount("1", "fixed"),
            {
                content: "Check that the discount line doesn't display a price per unit",
                trigger:
                    '.order-container .orderline:has(.product-name:contains("discount")):not(:has(.price-per-unit))',
            },
            FeedbackScreen.checkTicketData({
                orderlines: [
                    { name: "Desk Pad" },
                    {
                        name: "discount",
                        cssRules: [{ css: "[name='standard-unit-price']", negation: true }],
                    },
                ],
            }),
            ...addDiscount("25", "percent"),
            {
                content: "Check that the discount line still doesn't display a price per unit",
                trigger:
                    '.order-container .orderline:has(.product-name:contains("discount")):not(:has(.price-per-unit))',
            },
            Order.hasLine({
                productName: "discount (-25%)",
            }),
            FeedbackScreen.checkTicketData({
                orderlines: [
                    { name: "Desk Pad" },
                    {
                        name: "discount (-25%)",
                        cssRules: [{ css: "[name='standard-unit-price']", negation: true }],
                    },
                ],
            }),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
        ].flat(),
});
