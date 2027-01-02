import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import {
    contains,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { CartTotal } from "@website_sale/js/cart_total/cart_total";

defineMailModels();

test("applying a code that changes the currency reloads the page", async () => {
    const cartData = { currency_id: 1, is_promo_code_view_active: true, totals: {} };
    onRpc("/shop/cart/data", () => cartData);
    onRpc("/shop/code/apply", () => ({
        success: true,
        cart_data: { ...cartData, currency_id: 2 },
    }));
    patchWithCleanup(location, { reload: () => expect.step("reload") });

    await mountWithCleanup(CartTotal, {
        props: { templateData: {}, fromConfirmationPage: false, hidePromotions: false },
    });
    await contains("input[name='promo']").edit("CODE");

    await expect.waitForSteps(["reload"]);
});
