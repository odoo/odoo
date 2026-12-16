import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("payment_loyalty.invoice_gift_card_payment", {
    steps: () => [
        {
            content: "Open the payment dialog",
            trigger: 'a[data-bs-target="#pay_with"]',
            run: "click",
        },
        {
            content: "Select the Gift Card payment method",
            trigger: '#pay_with input[name="o_payment_radio"][data-provider-code="gift_card"]',
            run: "click",
        },
        {
            content: "Enter the gift card code",
            trigger: '#pay_with input[name="o_gift_card_code"]',
            run: "edit GIFT-100",
        },
        {
            content: "Pay with the gift card",
            trigger: '#pay_with button[name="o_payment_submit_button"]:enabled',
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Check that the customer lands back on the invoice with the payment status",
            trigger: '[name="o_payment_status_alert"]',
        },
    ],
});
