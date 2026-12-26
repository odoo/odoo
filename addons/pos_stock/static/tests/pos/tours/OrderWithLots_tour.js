/** @odoo-module */

import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as StockProductScreen from "@pos_stock/../tests/pos/tours/utils/product_screen_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as Numpad from "@point_of_sale/../tests/generic_helpers/numpad_util";
import * as PreparationReceipt from "@point_of_sale/../tests/pos/tours/utils/preparation_receipt_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as StockFeedbackScreen from "@pos_stock/../tests/pos/tours/utils/feedback_screen_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_03_pos_with_lots", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),

            ProductScreen.clickDisplayedProduct("Monitor Stand"),
            StockProductScreen.enterLotNumber("1", "lot"),
            ProductScreen.selectedOrderlineHas("Monitor Stand", "1"),
            ProductScreen.clickReview(),
            { ...ProductScreen.clickLine("Monitor Stand")[0], isActive: ["mobile"] },
            Numpad.click("2"),
            { ...ProductScreen.back(), isActive: ["mobile"] },
            ProductScreen.totalAmountIs("6.38"),
            ProductScreen.clickDisplayedProduct("Monitor Stand"),
            StockProductScreen.enterLotNumber("2", "lot"),
            ProductScreen.clickReview(),
            { ...ProductScreen.clickLine("Monitor Stand")[0], isActive: ["mobile"] },
            Numpad.click("3"),
            { ...ProductScreen.back(), isActive: ["mobile"] },
            ProductScreen.totalAmountIs("15.95"),
            ProductScreen.clickPriceList("min_quantity ordering"),
            ProductScreen.totalAmountIs("5.00"),
            ProductScreen.clickReview(),
            { ...ProductScreen.clickLine("Monitor Stand")[0], isActive: ["mobile"] },
            Numpad.click("⌫"),
            { ...ProductScreen.back(), isActive: ["mobile"] },
            ProductScreen.totalAmountIs("6.38"),
            ProductScreen.clickReview(),
            StockProductScreen.clickLotIcon(),
            Dialog.confirm(),
            { ...ProductScreen.orderLineHas("Monitor Stand", "2")[0], isActive: ["desktop"] },
            { ...ProductScreen.back(), isActive: ["mobile"] },
            ProductScreen.isShown(),
            ProductScreen.clickDisplayedProduct("Monitor Stand"),
            StockProductScreen.enterLotNumber("147259", "lot"),
            {
                content: "Check the content of the preparation receipt for '147259' lot number",
                trigger: "body",
                run: async () => {
                    const receipts = await PreparationReceipt.generatePreparationReceipts();
                    if (!receipts[0].innerHTML.includes("147259")) {
                        throw new Error("Lot number 147259 not found in printed receipt");
                    }
                },
            },
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            Chrome.closePrintingWarning(),
            FeedbackScreen.isShown(),
            StockFeedbackScreen.checkTicketData({
                orderlines: [
                    { name: "Monitor Stand", cssRules: [{ css: ".lot-number", text: "1" }] },
                    { name: "Monitor Stand", cssRules: [{ css: ".lot-number", text: "2" }] },
                    { name: "Monitor Stand", cssRules: [{ css: ".lot-number", text: "147259" }] },
                ],
            }),
        ].flat(),
});
