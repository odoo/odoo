import * as PosLoyalty from "@pos_loyalty/../tests/tours/utils/pos_loyalty_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import { registry } from "@web/core/registry";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";

registry.category("web_tour.tours").add("GiftCardProgramTour1", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.orderTotalIs("50.00"),
            PosLoyalty.finalizeOrder("Cash", "50"),
        ].flat(),
});

registry.category("web_tour.tours").add("GiftCardProgramTour2", {
    steps: () =>
        [
            Chrome.startPoS(),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "044123456"),
            PosLoyalty.validatePayment(),
        ].flat(),
});

registry.category("web_tour.tours").add("GiftCardProgramTwoCardsTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Whiteboard Pen", "1", "35", "35.00"),
            ProductScreen.clickPayButton(),
            // Pay with two gift cards of the same program: both payment lines must stay.
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "044111111"),
            Dialog.proceed({ title: "unpaid gift card" }),
            PaymentScreen.selectedPaymentlineHas("Gift Card (044111111)", "20.00"),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "044222222"),
            Dialog.proceed({ title: "unpaid gift card" }),
            PaymentScreen.selectedPaymentlineHas("Gift Card (044222222)", "15.00"),
            PosLoyalty.validatePayment(),
        ].flat(),
});

registry.category("web_tour.tours").add("PosLoyaltyPointsGiftcard", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Gift Card", "1", "50", "50"),
            PosLoyalty.createManualGiftCard("044123456", 50),
            PosLoyalty.orderTotalIs("50.00"),
            PosLoyalty.finalizeOrder("Cash", "50"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("AAAA"),
            ProductScreen.addOrderline("product_a", "1"),
            PosLoyalty.pointsAwardedAre("100"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "044123456"),
            PaymentScreen.selectedPaymentlineHas("Gift Card (044123456)", "50.00"),
            PaymentScreen.clickPaymentMethod("Cash"),
            PosLoyalty.validatePayment(),
        ].flat(),
});

registry.category("web_tour.tours").add("PhysicalGiftCardProgramSaleTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Gift Card", "1", "50", "50"),
            PosLoyalty.createManualGiftCard("test-card-0000", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1", "125"),
            PosLoyalty.orderTotalIs("125"),
            PosLoyalty.finalizeOrder("Cash", "125"),
            ProductScreen.addOrderline("Gift Card", "1", "50", "50"),
            PosLoyalty.createManualGiftCard("test-card-0001", 100),
            PosLoyalty.clickPhysicalGiftCard("test-card-0001"),
            ProductScreen.selectedOrderlineHas("Gift Card", "1", "100"),
            ProductScreen.addOrderline("Gift Card", "1", "50", "50"),
            PosLoyalty.createManualGiftCard("new-card-0001", 250),
            PosLoyalty.clickPhysicalGiftCard("new-card-0001"),
            ProductScreen.selectedOrderlineHas("Gift Card", "1", "250"),
            PosLoyalty.orderTotalIs("350"),
            PosLoyalty.finalizeOrder("Cash", "350"),
        ].flat(),
});

registry.category("web_tour.tours").add("MultiplePhysicalGiftCardProgramSaleTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.clickGiftCardProgram("Gift Cards1"),
            PosLoyalty.createManualGiftCard("test-card-0000", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1.00", "125"),
            PosLoyalty.orderTotalIs("125"),
            PosLoyalty.finalizeOrder("Cash", "125"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.clickGiftCardProgram("Gift Cards2"),
            PosLoyalty.createManualGiftCard("test-card-0001", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1.00", "125"),
            PosLoyalty.orderTotalIs("125"),
            PosLoyalty.finalizeOrder("Cash", "125"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.clickGiftCardProgram("Gift Cards3"),
            PosLoyalty.createManualGiftCard("test-card-0002", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1.00", "125"),
            PosLoyalty.orderTotalIs("125"),
            PosLoyalty.finalizeOrder("Cash", "125"),
        ].flat(),
});

registry.category("web_tour.tours").add("GiftCardProgramInvoice", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("A Test Partner"),
            PosLoyalty.orderTotalIs("50.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickInvoiceButton(),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_physical_gift_card_invoiced", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("AABBCC Test Partner"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.createManualGiftCard("test-card-1234", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1.00", "125"),
            PosLoyalty.orderTotalIs("125"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickInvoiceButton(),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_physical_gift_card", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),

            // Pay with gift_card_generated_but_not_sold - Warning is triggered
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_generated_but_not_sold"),
            Dialog.cancel({ title: "unpaid gift card" }),
            PosLoyalty.discardLoyaltyCardPayment(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PosLoyalty.validatePayment(),

            ProductScreen.clickDisplayedProduct("Gift Card"),

            // Gift card cannot be used as it's already linked to a partner
            PosLoyalty.useExistingLoyaltyCard("gift_card_partner", false),
            // Gift card cannot be used as it's expired
            PosLoyalty.useExistingLoyaltyCard("gift_card_expired", false),
            // Gift card is already sold
            PosLoyalty.useExistingLoyaltyCard("gift_card_sold", false),

            // Sell the unsold gift card
            PosLoyalty.useExistingLoyaltyCard("gift_card_generated_but_not_sold", true),
            ProductScreen.selectedOrderlineHas("Gift Card", "1", "60.00"),
            ProductScreen.clickNumpad("2"), // Cannot edit a physical gift card
            Dialog.proceed({
                title: "gift card",
                body: "you cannot change the quantity or the price of a physical gift card.",
                button: "ok",
            }), // Warning is triggered
            PosLoyalty.orderTotalIs("60.00"),
            PosLoyalty.finalizeOrder("Cash", "60"),

            // Pay with gift_card_valid
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_valid"),
            PaymentScreen.selectedPaymentlineHas("Gift Card (gift_card_valid)", "3.20"),
            PosLoyalty.validatePayment(),

            // Pay with gift_card_partner: the card of a partner can pay the order of anyone
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_partner"),
            PaymentScreen.selectedPaymentlineHas("Gift Card (gift_card_partner)", "3.20"),
            PosLoyalty.validatePayment(),

            // Pay with gift_card_sold
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_sold"),
            PaymentScreen.selectedPaymentlineHas("Gift Card (gift_card_sold)", "6.40"),
            PosLoyalty.validatePayment(),

            // Pay with gift_card_generated_but_not_sold
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_generated_but_not_sold"),
            PaymentScreen.selectedPaymentlineHas(
                "Gift Card (gift_card_generated_but_not_sold)",
                "12.80"
            ),
            PosLoyalty.validatePayment(),

            // Try to pay with the expired gift card
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickDisplayedProduct("Whiteboard Pen"),
            ProductScreen.clickPayButton(),
            PosLoyalty.payWithLoyaltyCardCode("Gift Card", "gift_card_expired"),
            PosLoyalty.loyaltyCardPaymentErrorIs("No card with a balance was found for this code."),
            PosLoyalty.discardLoyaltyCardPayment(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PosLoyalty.validatePayment(),

            // Sell a new gift card with a partner
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("A powerful PoS man!"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            ProductScreen.clickNumpad("Price", "9", "9", "9"),
            PosLoyalty.orderTotalIs("999.00"),
            PosLoyalty.finalizeOrder("Cash", "999"),
        ].flat(),
});

registry.category("web_tour.tours").add("test_multiple_physical_gift_card_sale", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Gift Card"),
            PosLoyalty.createManualGiftCard("test-card-0000", 125),
            ProductScreen.selectedOrderlineHas("Gift Card", "1.00", "125"),
            ProductScreen.addOrderline("Gift Card", "1", "0", "0"),
            PosLoyalty.createManualGiftCard("test-card-0001", 100),
            PosLoyalty.finalizeOrder("Cash", "225"),
        ].flat(),
});
