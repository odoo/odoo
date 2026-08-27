import { registry } from "@web/core/registry";
import * as Utils from "@pos_self_order/../tests/tours/utils/common";
import * as CartPage from "@pos_self_order/../tests/tours/utils/cart_page_util";
import * as ProductPage from "@pos_self_order/../tests/tours/utils/product_page_util";
import * as LoyaltyCartPage from "@pos_self_order_loyalty/../tests/tours/utils/cart_page_util";

registry.category("web_tour.tours").add("self_order_loyalty_code_reward_configurator", {
    steps: () =>
        [
            Utils.clickBtn("Order Now"),
            ProductPage.clickProduct("Coca-Cola"),
            Utils.clickBtn("Checkout"),
            // The free product has an attribute that does not create variants: it's asked for
            LoyaltyCartPage.applyCode("BURGER-CODE"),
            ProductPage.setupAttribute([{ name: "Sauce", value: "Mayo" }]),
            Utils.clickBtn("Confirm"),
            CartPage.checkAttribute("Burger", [{ name: "Sauce", value: "Mayo" }]),
            // Without attributes, the free product is added directly
            LoyaltyCartPage.applyCode("FANTA-CODE"),
            LoyaltyCartPage.checkProductInCart("Fanta"),
        ].flat(),
});
