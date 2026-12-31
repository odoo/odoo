import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as ChromePos from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as ChromeRestaurant from "@pos_restaurant/../tests/tours/utils/chrome";
const Chrome = { ...ChromePos, ...ChromeRestaurant };
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as ProductScreenPos from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as ProductScreenResto from "@pos_restaurant/../tests/tours/utils/product_screen_util";
import * as Order from "@point_of_sale/../tests/generic_helpers/order_widget_util";
import * as TicketScreen from "@point_of_sale/../tests/pos/tours/utils/ticket_screen_util";
import { registry } from "@web/core/registry";
import { checkPreparationTicketData } from "@point_of_sale/../tests/pos/tours/utils/preparation_receipt_util";
const ProductScreen = { ...ProductScreenPos, ...ProductScreenResto };
import * as Notification from "@point_of_sale/../tests/generic_helpers/notification_util";

registry.category("web_tour.tours").add("pos_restaurant_sync", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),

            // Floating order
            FloorScreen.clickNewOrder(),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            ProductScreen.setTab("Test"),
            // Saved along with the next sync
            { trigger: ".pos-leftheader .table-button", run: "click" },
            FloorScreen.isShown(),

            // Order sent in preparation
            FloorScreen.clickTable("5"),
            Chrome.isTabActive("5"),
            ProductScreen.clickDisplayedProduct("Desk Organizer", false),
            {
                ...Dialog.confirm(),
                content: "validate the variant dialog (with default values)",
            },
            checkPreparationTicketData([
                { name: "Desk Organizer", qty: 1, attributes: ["S", "Leather"] },
            ]),
            ProductScreen.clickOrderButton(),
            FloorScreen.table({ name: "5", run: "click", waitForSync: false }),
            Notification.has(
                "This order is currently syncing, please wait a moment before loading it."
            ),
            Chrome.closePrintingWarning(),
            FloorScreen.clickTable("5"),
            ProductScreen.orderlinesHaveNoChange(),
            ProductScreen.totalAmountIs("5.87"),
            Chrome.leaveTable(),

            // Paid order
            FloorScreen.clickTable("4"),
            ProductScreen.clickDisplayedProduct("Coca-Cola", true),
            ProductScreen.clickDisplayedProduct("Minute Maid", true),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            Chrome.closePrintingWarning(),
            FeedbackScreen.clickNextOrder(),

            // Draft order with a payment line
            FloorScreen.clickTable("4"),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.emptyPaymentlines("2.20"),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.isShown(),
            ProductScreen.clickOrderButton(),
            Chrome.closePrintingWarning(),

            // Draft order to transfer after the second login
            FloorScreen.clickTable("2"),
            ProductScreen.clickDisplayedProduct("Coca-Cola", true),
            ProductScreen.clickDisplayedProduct("Minute Maid", true),
            Chrome.clickPlanButton(),
        ].flat(),
});

/* pos_restaurant_sync_second_login
 *
 * This tour should be run after the first tour is done.
 */
registry.category("web_tour.tours").add("pos_restaurant_sync_second_login", {
    steps: () =>
        [
            Chrome.startPoS(),
            FloorScreen.orderCountSyncedInTableIs("2", "2"),

            // The preparation changes were saved on the server
            FloorScreen.clickTable("5"),
            ProductScreen.orderlinesHaveNoChange(),
            ProductScreen.orderLineHas("Desk Organizer", 1, 5.87),
            Chrome.leaveTable(),

            // The payment line is still there, replace it
            FloorScreen.clickTable("4"),
            PaymentScreen.isShown(),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.isShown(),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            ProductScreen.totalAmountIs("4.40"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentlineDelButton("Bank", "2.20"),
            PaymentScreen.emptyPaymentlines("4.40"),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.isShown(),
            ProductScreen.clickOrderButton(),
            Chrome.closePrintingWarning(),

            // Add a second payment line to the synced one
            FloorScreen.clickTable("4"),
            PaymentScreen.isShown(),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.isShown(),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            ProductScreen.totalAmountIs("6.60"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.remainingIs("2.2"),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickBackToProductScreen(),
            ProductScreen.isShown(),
            Chrome.leaveTable(),

            // Transfer an order to another floor and pay it
            FloorScreen.clickTable("2"),
            ProductScreen.totalAmountIs("4.40"),
            ProductScreen.clickControlButton("Transfer"),
            FloorScreen.orderCountSyncedInTableIs("2", "2"),
            FloorScreen.clickFloor("Second Floor"),
            FloorScreen.clickTable("1"),
            Order.hasLine({
                productName: "Coca-Cola",
                quantity: 1,
                withClass: ":eq(0)",
                price: 2.2,
            }),
            Order.hasLine({
                productName: "Minute Maid",
                quantity: 1,
                withClass: ":eq(1)",
                price: 2.2,
            }),
            // Products are still merged after transferring the order
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            ProductScreen.totalAmountIs("6.60"),
            ProductScreen.clickNumpad("1"),
            ProductScreen.totalAmountIs("4.40"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            Chrome.closePrintingWarning(),
            FeedbackScreen.clickNextOrder(),

            // Delete the order of table 5 (-002) and load the floating one (-001)
            Chrome.clickOrders(),
            TicketScreen.deleteOrder("002"),
            Dialog.confirm(),
            Chrome.closePrintingWarning(),
            {
                content: "wait for order 002 to be actually deleted",
                trigger: ".ticket-screen:not(:has(.order-row:contains(002)))",
            },
            Chrome.isSyncStatusConnected(),
            TicketScreen.selectOrder("001"),
            TicketScreen.loadSelectedOrder(),
            ProductScreen.orderLineHas("Coca-Cola", 1),
            Chrome.clickPlanButton(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_order_changes_and_refund", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            Order.hasServiceFee("0.22"),
            Chrome.leaveTable(),

            // Change everything on the synced order
            FloorScreen.clickTable("5"),
            ProductScreen.addInternalNote("Hello world"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Acme Corporation"),
            ProductScreen.clickPriceList("Second Pricelist"),
            ProductScreen.clickLine("Coca-Cola"),
            ProductScreen.clickNumpad("3"),
            Order.hasLine({ productName: "Coca-Cola", quantity: 3 }),
            ProductScreen.addInternalNote("Demo note"),
            Order.hasServiceFee("0.66"),
            Chrome.leaveTable(),

            FloorScreen.clickTable("5"),
            ProductScreen.totalAmountIs("7.26"),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.clickNextOrder(),

            // Refund one product and the service fee
            FloorScreen.clickTable("4"),
            ProductScreen.clickRefund(),
            TicketScreen.selectOrder("001"),
            ProductScreen.clickNumpad("1"),
            TicketScreen.toRefundTextContains("1", "Coca-Cola"),
            {
                content: "select the service fee line for refund",
                trigger: '.ticket-screen .orderline:has(.product-name:contains("Service Fee"))',
                run: "click",
            },
            ProductScreen.clickNumpad("1"),
            TicketScreen.toRefundTextContains("1", "Service Fee"),
            TicketScreen.confirmRefund(),
            PaymentScreen.isShown(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
        ].flat(),
});
