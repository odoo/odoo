/* global posmodel */

import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as ChromePos from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as ChromeRestaurant from "@pos_restaurant/../tests/tours/utils/chrome";
import * as ProductScreenPos from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as ProductScreenResto from "@pos_restaurant/../tests/tours/utils/product_screen_util";
import * as FloorScreen from "@pos_restaurant/../tests/tours/utils/floor_screen_util";
import * as DeviceSynchronization from "@pos_restaurant/../tests/tours/utils/devices_synchronization";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import { registry } from "@web/core/registry";

const ProductScreen = { ...ProductScreenPos, ...ProductScreenResto };
const Chrome = { ...ChromePos, ...ChromeRestaurant };

const leaveTable = () => [
    { trigger: ".pos-leftheader .table-button", run: "click" },
    {
        content: "wait for the orders to be saved on the server",
        trigger: ".floor-map",
        async run({ waitUntil }) {
            const isSaved = () => {
                const { orderToCreate, orderToUpdate } = posmodel.getPendingOrder();
                return ![...orderToCreate, ...orderToUpdate].some((order) => order.isDirty());
            };
            await waitUntil(isSaved, { timeout: 10000 });
        },
    },
];

registry.category("web_tour.tours").add("test_devices_synchronization", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            FloorScreen.clickTable("5"),

            // Lines and partner changed by another device appear on the open order
            ProductScreen.orderlineIsToOrder("Coca-Cola"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Acme Corporation"),
            leaveTable(),
            FloorScreen.clickTable("5"),
            DeviceSynchronization.updateOrder({
                newLine: ["Water", 2],
                lineQuantity: ["Coca-Cola", 44],
                partnerName: "Lumber Inc",
            }),
            ProductScreen.orderlineIsToOrder("Water"),
            ProductScreen.orderLineHas("Coca-Cola", "44"),
            ProductScreen.checkTotalAmount(101.2),
            ProductScreen.customerIs("Lumber Inc"),

            // The order is paid from another device
            DeviceSynchronization.markOrderAsPaid(),
            ProductScreen.orderIsEmpty(),

            // Orders created by another device update the floor plan
            leaveTable(),
            DeviceSynchronization.createNewOrderOnTable("5", [
                ["Coca-Cola", 1],
                ["Water", 2],
            ]),
            DeviceSynchronization.createNewOrderOnTable("4", [
                ["Coca-Cola", 50],
                ["Water", 30],
            ]),
            FloorScreen.orderCountSyncedInTableIs("5", 3),
            FloorScreen.orderCountSyncedInTableIs("4", 80),
            FloorScreen.clickTable("4"),
            ProductScreen.checkTotalAmount(176.0),
            leaveTable(),

            // Two devices create an order on the same table
            FloorScreen.clickTable("2"),
            ProductScreen.clickDisplayedProduct("Coca-Cola"),
            DeviceSynchronization.createNewOrderOnTable("2", [
                ["Coca-Cola", 2],
                ["Water", 2],
            ]),
            ProductScreen.orderLineHas("Coca-Cola", "2"),
            ProductScreen.orderLineHas("Water", "2"),
            ProductScreen.clickDisplayedProduct("Water"),
            ProductScreen.clickLine("Coca-Cola", 2),
            ProductScreen.clickLine("Coca-Cola", 1),
            ProductScreen.clickLine("Water", 3),
            ProductScreen.clickPayButton(false),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            Chrome.closePrintingWarning(),
            FeedbackScreen.clickNextOrder(),
        ].flat(),
});
