import * as PosLoyalty from "@pos_loyalty/../tests/tours/utils/pos_loyalty_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("LoyaltyCardPaymentGiftCardCodeTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Whiteboard Pen", "1", "10", "10.00"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "GC-POS-PAY"),
            Dialog.proceed({ title: "unpaid gift card" }),
            PaymentScreen.selectedPaymentlineHas("Gift Card (GC-POS-PAY)", "10.00"),
            PosLoyalty.validatePayment(),
        ].flat(),
});

registry.category("web_tour.tours").add("LoyaltyCardPaymentEWalletCustomerTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Whiteboard Pen", "1", "10", "10.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("eWallet"),
            PosLoyalty.chooseCustomerOfLoyaltyCards("AAAA"),
            PosLoyalty.useLoyaltyCardWithBalance("50.00"),
            PaymentScreen.selectedPaymentlineHas("eWallet", "10.00"),
            PosLoyalty.validatePayment(),
        ].flat(),
});
