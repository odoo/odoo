import { test, expect } from "@odoo/hoot";
import { setupSelfPosEnv } from "@pos_self_order/../tests/unit/utils";
import { definePosSelfModels } from "@pos_self_order/../tests/unit/data/generate_model_definitions";
import { deactivateAllProgramsExcept } from "@pos_loyalty/../tests/unit/utils";

definePosSelfModels();

test("a gift card paying the whole self-order brings it to 0 when rounded globally", async () => {
    const store = await setupSelfPosEnv();
    deactivateAllProgramsExcept(store, [3]);
    store.company.tax_calculation_rounding_method = "round_globally";
    const order = store.currentOrder;

    // 9.25 with 10% off, 15% tax: untaxed 8.325, unrounded total 9.57375, rounded 9.58
    await store.addToCart(store.models["product.template"].get(5), 1);
    order.lines[0].update({ price_unit: 9.25, discount: 10 });
    expect(order.priceIncl).toBe(9.58);

    // A gift card of program #3 (reward #5: 50 per point) as /check-card-code returns it
    // when scanned on the payment page
    const card = store.models["loyalty.card"].create({
        code: "GIFT-SELF",
        points: 15,
        program_id: store.models["loyalty.program"].get(3),
    });
    order.active_payment_programs = [{ reward_id: 5, card_id: card.id }];
    order.recomputeRewards();

    // The server keeps this line as it is: the order total it computes is 0 too, so the
    // order is paid and the confirmation page opens (see syncCodeAppliedOnPaymentPage)
    const cardLine = order.lines.find((line) => line.card_id?.id === card.id);
    expect(cardLine.price_unit).toBeCloseTo(-9.57375, { digits: 5 });
    expect(order.priceIncl).toBe(0);
});
