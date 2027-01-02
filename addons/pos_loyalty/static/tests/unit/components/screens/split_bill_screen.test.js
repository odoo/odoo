import { test, expect } from "@odoo/hoot";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { deactivateAllProgramsExcept } from "@pos_loyalty/../tests/unit/utils";

definePosModels();

test("splitting is disabled once a reward is on the order", async () => {
    const store = await setupPosEnv();
    deactivateAllProgramsExcept(store, [3]);
    const order = await getFilledOrder(store);
    expect(order.splittableQuantity > 0).toBe(true);
    order.active_payment_programs = [{ reward_id: 5, card_id: 3 }];
    order.recomputeRewards();

    expect(order.lines.some((line) => line.is_reward_line)).toBe(true);
    expect(order.splittableQuantity).toBe(0);
});
