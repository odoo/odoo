import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PosSale from "@pos_sale/../tests/tours/utils/pos_sale_utils";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as Numpad from "@point_of_sale/../tests/generic_helpers/numpad_util";
import * as Utils from "@point_of_sale/../tests/generic_helpers/utils";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("POSSalePaymentScreenInvoiceOrder", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Product Test", "1"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("AAA - Test Partner invoice"),
            ProductScreen.clickPayButton(),

            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickInvoiceButton(),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            Chrome.waitRequest(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_sale_order_fp_different_from_partner_one", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            PosSale.settleSaleOrderByPrice("20.00"),
            ProductScreen.checkTaxAmount("10.00"),
            ProductScreen.checkFiscalPosition("Partner FP"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
            PosSale.settleSaleOrderByPrice("10.00"),
            ProductScreen.checkTaxAmount("0.00"),
            ProductScreen.checkFiscalPosition("Sale Order FP"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            FeedbackScreen.clickNextOrder(),
        ].flat(),
});

registry.category("web_tour.tours").add("PoSApplyDownpaymentWithExtraLine", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            PosSale.downPaymentFirstOrder("+10"),
            ProductScreen.clickDisplayedProduct("product_a"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
        ].flat(),
});

registry.category("web_tour.tours").add("test_variant_popup_qty_free", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Color Product"),
            {
                content: "Click on Inventory",
                trigger: 'button.accordion-header:contains("Inventory")',
                run: "click",
            },
            {
                content: "Check the variant's qty",
                trigger:
                    'div:not(:has(div)):contains("available,"):has(span.fw-bolder:contains("0"):not(:contains("50")))',
            },
            Dialog.confirm("Add"),
        ].flat(),
});

registry.category("web_tour.tours").add("test_settled_line_price_is_not_crossed_out", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            PosSale.settleNthOrder(1),
            {
                content: "The price of the settled line is not crossed out",
                trigger: Utils.negate(".oldPrice", ".order-container .orderline"),
            },
        ].flat(),
});

registry.category("web_tour.tours").add("test_full_down_payment_so_still_listed", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            PosSale.selectNthOrder(1),
            {
                content: "Apply a down payment (percentage)",
                trigger: ".selection-item:contains('Apply a down payment (percentage)')",
                run: "click",
            },
            Numpad.enterValue("100"),
            {
                content: "wait for down payment amount to be set",
                trigger: ".modal:not(.o_inactive_modal) .input-value:contains('100 %')",
            },
            Dialog.confirm("Apply"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.clickNextOrder(),
            ProductScreen.clickControlButton("Quotation / Order"),
            {
                content: "The fully down paid sale order is still listed",
                trigger: ".modal .o_data_row td:contains('Full Down Payment SO')",
            },
        ].flat(),
});

const settleSaleOrderByName = (name) => [
    ...ProductScreen.clickControlButton("Quotation / Order"),
    {
        content: `Select the sale order ${name}`,
        trigger: `.modal .o_data_row td:contains('${name}')`,
        run: "click",
    },
    {
        content: "Settle the order",
        trigger: ".selection-item:contains('Settle the order')",
        run: "click",
    },
];

registry.category("web_tour.tours").add("test_zero_and_negative_so_listed", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            settleSaleOrderByName("Negative SO"),
            ProductScreen.totalAmountIs("-10.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.clickNextOrder(),
            settleSaleOrderByName("Return SO"),
            ProductScreen.totalAmountIs("-10.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.clickNextOrder(),
            settleSaleOrderByName("Zero SO"),
            ProductScreen.totalAmountIs("0.00"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickValidate(),
            FeedbackScreen.clickNextOrder(),
            // The settled sale orders are no longer listed
            ...ProductScreen.clickControlButton("Quotation / Order"),
            {
                content: "Check that the orders list is empty",
                trigger: ".modal .o_nocontent_help:contains('No record found')",
            },
        ].flat(),
});

registry.category("web_tour.tours").add("test_pay_in_pos_from_sale_order", {
    steps: () =>
        [
            {
                content: "Click on the Pay in PoS button",
                trigger: ".o_field_pay_in_pos button:contains('Pay in Shop'):contains('100.00')",
                run: "click",
                expectUnloadPage: true,
            },
            PaymentScreen.emptyPaymentlines("100.00"),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            FeedbackScreen.isShown(),
            Chrome.waitRequest(),
        ].flat(),
});
