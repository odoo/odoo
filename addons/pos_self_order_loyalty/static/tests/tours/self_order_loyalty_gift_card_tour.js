import { registry } from "@web/core/registry";
import * as Utils from "@pos_self_order/../tests/tours/utils/common";
import * as ProductPage from "@pos_self_order/../tests/tours/utils/product_page_util";
import * as PaymentPage from "@pos_self_order/../tests/tours/utils/payment_page_util";
import * as LoyaltyPaymentPage from "@pos_self_order_loyalty/../tests/tours/utils/payment_page_util";

registry.category("web_tour.tours").add("self_order_loyalty_remove_gift_card", {
    steps: () =>
        [
            Utils.clickBtn("Order Now"),
            ProductPage.clickProduct("Big Box"),
            Utils.clickBtn("Checkout"),
            Utils.clickBtn("Pay"),
            PaymentPage.isShown(),
            // Two cards paying part of the order each: the rest is paid with another method
            LoyaltyPaymentPage.useGiftCard("GIFT-TOUR-A"),
            LoyaltyPaymentPage.checkGiftCard("UR-A", "5.00"),
            LoyaltyPaymentPage.useGiftCard("GIFT-TOUR-B"),
            LoyaltyPaymentPage.checkGiftCard("UR-B", "3.00"),
            LoyaltyPaymentPage.checkAmountToPay("12.00"),
            // Removing one card keeps the other
            LoyaltyPaymentPage.removeGiftCard("UR-A"),
            LoyaltyPaymentPage.checkNoGiftCard("UR-A"),
            LoyaltyPaymentPage.checkGiftCard("UR-B", "3.00"),
            LoyaltyPaymentPage.checkAmountToPay("17.00"),
        ].flat(),
});
