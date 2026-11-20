import { test, expect } from "@odoo/hoot";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { deactivateAllProgramsExcept } from "@pos_loyalty/../tests/unit/utils";

definePosModels();

test("the gift card left on a split order is limited to its total", async () => {
    const store = await setupPosEnv();
    deactivateAllProgramsExcept(store, [3]);
    const order = await getFilledOrder(store);
    order.active_payment_programs = [{ reward_id: 5, card_id: 3 }];
    order.recomputeRewards();
    expect(order.priceIncl).toBe(0);

    const screen = await mountWithCleanup(SplitBillScreen, { props: { orderUuid: order.uuid } });
    screen.onClickLine(order.lines[0]);
    await screen.createSplittedOrder();

    expect(order.priceIncl).toBe(0);
});
