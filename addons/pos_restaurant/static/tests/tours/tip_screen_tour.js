import * as ProductScreenPos from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as ProductScreenResto from "@pos_restaurant/../tests/tours/utils/product_screen_util";
const ProductScreen = { ...ProductScreenPos, ...ProductScreenResto };
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as TicketScreen from "@point_of_sale/../tests/pos/tours/utils/ticket_screen_util";
import * as TipScreen from "@point_of_sale/../tests/pos/tours/utils/tip_screen_util";
import * as NumberPopup from "@point_of_sale/../tests/generic_helpers/number_popup_util";
import * as ChromePos from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as ChromeRestaurant from "@pos_restaurant/../tests/tours/utils/chrome";
import { negateStep } from "@point_of_sale/../tests/generic_helpers/utils";
const Chrome = { ...ChromePos, ...ChromeRestaurant };
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("PosResTipScreenTour", {
    steps: () =>
        [
            // order 1: synced while draft, tip chosen after payment, settled from the ticket screen
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("2"),
            ProductScreen.addOrderline("Minute Maid", "1", "2"),
            ProductScreen.clickControlButton("Guest"),
            NumberPopup.enterValue("2"),
            NumberPopup.isShown("2"),
            Dialog.confirm(),
            ProductScreen.guestNumberIs("2"),
            ProductScreen.clickCloseButton(),
            Chrome.clickPlanButton(),
            Chrome.isSynced(),
            FloorScreen.clickTable("2"),
            ProductScreen.totalAmountIs("2.0"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            TipScreen.isShown(),
            Chrome.clickPlanButton(),
            FloorScreen.isShown(),
            Chrome.clickOrders(),
            TicketScreen.selectFilter("Active"),
            TicketScreen.selectOrderByPrice("2.0"),
            TicketScreen.loadSelectedOrder(),
            TipScreen.clickPercentTip("20%"),
            TipScreen.inputAmountIs("0.40"),
            Chrome.clickPlanButton(),
            FloorScreen.isShown(),
            Chrome.clickOrders(),
            TicketScreen.selectFilter("Tipping"),
            TicketScreen.tipContains("0.40"),
            TicketScreen.settleTips(),
            Chrome.clickPlanButton(),

            // order 2: never synced before payment, tip settled from the tip screen
            FloorScreen.clickTable("5"),
            ProductScreen.addOrderline("Coca-Cola", "2", "2"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            TipScreen.isShown(),
            TipScreen.setCustomTip(1.0),
            TipScreen.clickSettle(),
            FeedbackScreen.isShown(),
            negateStep({ trigger: ".feedback-screen .edit-order-payment" }),
            FeedbackScreen.clickNextOrder(),

            // order 3: tip added during the payment, then the payments are edited
            FloorScreen.clickTable("2"),
            ProductScreen.addOrderline("Minute Maid", "1", "3"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickTipButton(),
            NumberPopup.enterValue("1"),
            Dialog.proceed({ title: "add tip", button: "confirm" }),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.selectedPaymentlineHas("Cash", "4.00"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickEditPayment(),
            PaymentScreen.clickTipButton(),
            NumberPopup.enterValue("5"),
            Dialog.proceed({ title: "change tip", button: "confirm" }),
            PaymentScreen.selectedPaymentlineHas("Cash", "8.00"),
            PaymentScreen.clickPaymentlineDelButton("Cash", "8.00"),
            PaymentScreen.enterPaymentLineAmount("Bank", "2", true, { amount: 2 }),
            PaymentScreen.clickPaymentMethod("Cash", true, { amount: 6 }),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
            FloorScreen.isShown(),
        ].flat(),
});
