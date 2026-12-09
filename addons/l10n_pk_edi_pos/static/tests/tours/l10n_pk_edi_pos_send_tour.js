import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as FeedbackScreen from "@point_of_sale/../tests/pos/tours/utils/feedback_screen_util";
import * as Notification from "@point_of_sale/../tests/generic_helpers/notification_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as TicketScreen from "@point_of_sale/../tests/pos/tours/utils/ticket_screen_util";
import { negate } from "@point_of_sale/../tests/generic_helpers/utils";
import { registry } from "@web/core/registry";

function fbrErrorIs(error) {
    return {
        content: `the FBR error is "${error}"`,
        trigger: `.modal .alert-danger:contains("${error}")`,
    };
}

function clickSendToFbr() {
    return {
        content: "send the order to the FBR",
        trigger: '.modal button:contains("Send to FBR"):not([disabled])',
        run: "click",
    };
}

registry.category("web_tour.tours").add("l10n_pk_edi_pos_send_to_fbr_tour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Letter Tray", "1"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            // 1st FBR call: the connection is refused.
            Dialog.is({ title: "FBR Error", body: "Connection error: could not reach the FBR." }),
            Dialog.confirm(),
            FeedbackScreen.clickNextOrder(),
            Chrome.clickOrders(),
            TicketScreen.selectFilter("Paid"),
            TicketScreen.selectOrder("001"),
            TicketScreen.clickControlButton("Details"),
            fbrErrorIs("Connection error: could not reach the FBR."),
            // 2nd FBR call: the FBR rejects the invoice.
            clickSendToFbr(),
            Notification.has("The order could not be sent to the FBR: Invalid HS Code", "danger"),
            fbrErrorIs("Invalid HS Code"),
            // 3rd FBR call: the FBR accepts it.
            clickSendToFbr(),
            Notification.has("The order was sent to the FBR", "success"),
            {
                content: "the FBR invoice number is shown",
                trigger: '.modal .field-details:contains("9000052011142444901")',
            },
            {
                content: "the error and the button are gone",
                trigger: negate('.modal .alert-danger, .modal button:contains("Send to FBR")'),
            },
        ].flat(),
});
