import { click, expect, queryOne, test, waitFor } from "@odoo/hoot";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { mountWithCleanup, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { definePosSelfModels } from "@pos_self_order/../tests/unit/data/generate_model_definitions";
import { getFilledSelfOrder, setupSelfPosEnv } from "@pos_self_order/../tests/unit/utils";

definePosSelfModels();

test("the kiosk checks the payment when the countdown expires and on Back", async () => {
    let paid = false;
    const store = await setupSelfPosEnv();
    store.models["pos.payment.method"].create({
        name: "QRPH",
        payment_method_type: "bank_qr_code",
        qr_code_method: "ph_qrph_maya",
    });
    onRpc("/kiosk/payment_method_action/l10n_ph_kiosk_qrph_create_payment", () => ({
        qr_content: "payload",
        expires_in: 180,
        short_payment: null,
    }));
    onRpc("/kiosk/payment_method_action/l10n_ph_kiosk_qrph_verify_payment", () => {
        expect.step("verify");
        return { paid, short_payment: null };
    });
    await getFilledSelfOrder(store);
    const paymentPage = await mountWithCleanup(PaymentPage, {});
    patchWithCleanup(paymentPage.router, { back: () => expect.step("back") });
    await click(queryOne("button:text(QRPH)"));
    await waitFor(".o_qrph_countdown");

    await advanceTime(180_000);
    await animationFrame();
    expect.verifySteps(["verify"]);
    expect(".o_qrph_countdown").toHaveText("Payment expired");
    // An abandoned kiosk does not keep asking Maya.
    await advanceTime(180_000);
    expect.verifySteps([]);

    // Back leaves only if the payment was not received.
    await click(queryOne("button:text(Back)"));
    await animationFrame();
    expect.verifySteps(["verify", "back"]);

    paid = true;
    await click(queryOne("button:text(Back)"));
    await animationFrame();
    expect.verifySteps(["verify"]);
});
