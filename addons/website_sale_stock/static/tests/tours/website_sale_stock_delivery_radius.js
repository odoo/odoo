import { registry } from "@web/core/registry";
import * as tourUtils from "@website_sale/js/tours/tour_utils";

registry.category("web_tour.tours").add("website_sale_stock.delivery_radius", {
    steps: () => [
        ...tourUtils.addToCartFromProductPage(),
        tourUtils.goToCart(),
        tourUtils.goToCheckout(),
        {
            content: "Check that the delivery method within its radius is offered",
            trigger: "#o_delivery_methods label:text(Within 25 km)",
        },
        {
            content: "Check that the delivery method beyond its radius is not offered",
            trigger: "#o_delivery_methods:not(:has(label:text(Within 10 km)))",
        },
    ],
});
