import { registry } from "@web/core/registry";
import * as wsTourUtils from "@website_sale/js/tours/tour_utils";
import { assertRewardAmounts, submitCouponCode } from "@website_sale_loyalty/../tests/tours/tour_utils";

registry.category("web_tour.tours").add("website_sale_loyalty.update_shipping_after_discount", {
    steps: () => [
        ...wsTourUtils.addToCartFromProductPage(),
        wsTourUtils.goToCart(),
        wsTourUtils.goToCheckout(),
        wsTourUtils.selectDeliveryCarrier("delivery1"),
        ...wsTourUtils.assertCartAmounts({
            total: "100.00",
            delivery: "0.00", // $100 is over $75 `free_over` amount, so free shipping
        }),
        wsTourUtils.confirmOrder(),
        ...submitCouponCode('test-50pc'),
        ...wsTourUtils.assertCartAmounts({
            total: "55.00",
            delivery: "5.00", // $50 is below $75 `free_over` amount, so no free shipping
        }),
        ...assertRewardAmounts({ discount: "- 50.00" }), // The discount doesn't apply to shipping
    ],
});
