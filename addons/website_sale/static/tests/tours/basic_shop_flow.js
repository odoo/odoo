import { registry } from "@web/core/registry";
import * as tourUtils from "@website_sale/js/tours/tour_utils";

registry.category("web_tour.tours").add("website_sale.basic_shop_flow", {
    steps: () => [
        ...tourUtils.searchProduct("Test Product", { select: true }),
        ...tourUtils.addToCartFromProductPage(),
        tourUtils.goToCart(),
        tourUtils.goToCheckout(),
        tourUtils.confirmOrder(),
        ...tourUtils.payWithTransfer({
            redirect: true,
            expectUnloadPage: true,
            waitFinalizeYourPayment: true,
        }),
    ],
});

registry.category("web_tour.tours").add("shop_repair_product", {
    steps: () => [
        ...tourUtils.searchProduct("Test Service Product", { select: true }),
        ...tourUtils.addToCartFromProductPage(),
        tourUtils.goToCart(),
    ],
});
