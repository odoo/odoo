import * as Utils from "@pos_self_order/../tests/tours/utils/common";
import * as CartPage from "@pos_self_order/../tests/tours/utils/cart_page_util";

export function applyCode(code) {
    return [CartPage.fillInput("Discount code", code), Utils.clickBtn("Apply")];
}

export function checkProductInCart(productName) {
    return {
        content: `${productName} is in the cart`,
        trigger: `.product-cart-item:contains("${productName}")`,
    };
}
