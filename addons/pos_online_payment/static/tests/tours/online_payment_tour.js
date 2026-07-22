import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_selected_customer_after_adding_payment_sync", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Letter Tray", "10"),
            ProductScreen.selectedOrderlineHas("Letter Tray", "10.0"),
            ProductScreen.clickPayButton(),
            PaymentScreen.totalIs("48.0"),
            PaymentScreen.emptyPaymentlines("48.0"),
            PaymentScreen.clickPaymentMethod("Online payment"),
            PaymentScreen.selectedPaymentlineHas("Online payment", "48.0"),
            PaymentScreen.clickPartnerButton(),
            PaymentScreen.clickCustomer("A simple PoS man!"),
            PaymentScreen.validateButtonIsHighlighted(true),
            PaymentScreen.clickValidate(),
            Dialog.is("Scan to Pay"),
        ].flat(),
});
<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
||||||| 1c0d65b89f9e5480c599ef5eeac689f8acb488f2

registry.category("web_tour.tours").add("test_payment_method_customer_required", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Letter Tray", "1"),
            ProductScreen.clickPayButton(),
            PaymentScreen.totalIs("4.80"),
            PaymentScreen.clickPaymentMethod("Online payment"),
            PaymentScreen.selectedPaymentlineHas("Online payment", "4.80"),
            PaymentScreen.validateButtonIsHighlighted(false),
            PaymentScreen.clickPartnerButton(),
            PaymentScreen.clickCustomer("A Test Partner"),
            PaymentScreen.validateButtonIsHighlighted(true),
            PaymentScreen.clickValidate(),
            Dialog.is({ title: "Payment provider requirement" }),
        ].flat(),
});
=======

registry.category("web_tour.tours").add("test_payment_method_customer_required", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Letter Tray", "1"),
            ProductScreen.clickPayButton(),
            PaymentScreen.totalIs("4.80"),
            PaymentScreen.clickPaymentMethod("Online payment"),
            PaymentScreen.selectedPaymentlineHas("Online payment", "4.80"),
            PaymentScreen.validateButtonIsHighlighted(false),
            PaymentScreen.clickPartnerButton(),
            PaymentScreen.clickCustomer("A Test Partner"),
            PaymentScreen.validateButtonIsHighlighted(true),
            PaymentScreen.clickValidate(),
            Dialog.is({ title: "Payment provider requirement" }),
        ].flat(),
});

registry.category("web_tour.tours").add("RestaurantOnlinePaymentTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Letter Tray", "1"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Online payment"),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.clickDisplayedProduct("Letter Tray"),
            ProductScreen.selectedOrderlineHas("Letter Tray", "2.0"),
            ProductScreen.clickPayButton(),
            PaymentScreen.totalIs("9.60"),
            PaymentScreen.clickPaymentlineDelButton("Online payment", "4.80"),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
        ].flat(),
});
>>>>>>> 21bdf771466f7c08af9f974f77092fcbace07d2d
