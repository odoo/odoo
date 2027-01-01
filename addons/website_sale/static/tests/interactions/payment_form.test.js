import { expect, test } from "@odoo/hoot";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { getService, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";

setupInteractionWhiteList("payment.payment_form");

test("changing the cart reloads the payment page", async () => {
    patchWithCleanup(location, { reload: () => expect.step("reload") });
    await startInteractions(
        `<form id="o_payment_form" data-transaction-route="/shop/payment/transaction/1"/>`
    );

    getService("cart").bus.trigger("cart_amount_changed", [5, 500]);

    expect.verifySteps(["reload"]);
});
