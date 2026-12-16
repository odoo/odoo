import { registry } from "@web/core/registry";
import * as wsTourUtils from "@website_sale/js/tours/tour_utils";
import { submitCouponCode } from "@website_sale_loyalty/../tests/tours/tour_utils";

function assertLoyaltyCardPayment(label) {
    return {
        content: `Check that the ${label} pays the order`,
        trigger: `tr[name="o_gift_card_payment"]:contains("${label}")`,
    };
}

function assertRemainingAmount(amount) {
    return {
        content: "Check the amount left to pay",
        trigger: `tr[name="o_order_remaining_amount"] .oe_currency_value:text(${amount})`,
    };
}

function payRestWithDemo() {
    return [
        {
            content: "Select the Demo payment method",
            trigger: 'input[name="o_payment_radio"][data-payment-method-code="demo"]',
            run: "click",
        },
        {
            content: "Enter the card number",
            trigger: 'input[name="customer_input"]',
            run: "edit 4242424242424242",
        },
        ...wsTourUtils.pay({ expectUnloadPage: true }),
    ];
}

function assertOrderConfirmed() {
    return {
        content: "Check that the confirmation page is shown",
        trigger: 'h3:contains("Thank you for your order.")',
    };
}

registry.category("web_tour.tours").add("website_sale_loyalty.gift_card_partial_payment", {
    steps: () => [
        ...wsTourUtils.addToCartFromProductPage(),
        wsTourUtils.goToCart(),
        ...submitCouponCode("GIFT-40"),
        assertLoyaltyCardPayment("GIFT-40"),
        assertRemainingAmount("60.00"),
        wsTourUtils.goToCheckout(), // Only services: the checkout step is skipped
        ...payRestWithDemo(),
        assertOrderConfirmed(),
    ],
});

registry.category("web_tour.tours").add("website_sale_loyalty.gift_card_full_payment", {
    steps: () => [
        ...wsTourUtils.addToCartFromProductPage(),
        wsTourUtils.goToCart(),
        ...submitCouponCode("GIFT-200"),
        assertLoyaltyCardPayment("GIFT-200"),
        wsTourUtils.goToCheckout(), // Only services: the checkout step is skipped
        {
            content: "Confirm the order that the gift card fully pays",
            trigger: 'form[name="o_wsale_confirm_order"] button[name="o_payment_submit_button"]',
            run: "click",
            expectUnloadPage: true,
        },
        assertOrderConfirmed(),
    ],
});

registry.category("web_tour.tours").add("website_sale_loyalty.ewallet_partial_payment", {
    steps: () => [
        ...wsTourUtils.addToCartFromProductPage(),
        wsTourUtils.goToCart(),
        {
            content: "Pay with the eWallet",
            trigger: 'form[name="use_ewallet"] button[name="o_ewallet_use"]',
            run: "click",
            expectUnloadPage: true,
        },
        assertLoyaltyCardPayment("eWallet"),
        assertRemainingAmount("70.00"),
        wsTourUtils.goToCheckout(), // Only services: the checkout step is skipped
        ...payRestWithDemo(),
        assertOrderConfirmed(),
    ],
});
