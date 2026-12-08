import { test, expect } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { OrdersHistoryPage } from "@pos_self_order/app/pages/order_history_page/order_history_page";
import { setupSelfPosEnv, getFilledSelfOrder, setServiceFee } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";

definePosSelfModels();

test("getNameAndDescription", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const [line1, line2] = order.lines;
    const comp = await mountWithCleanup(OrdersHistoryPage, { props: {} });

    expect(comp.getNameAndDescription(line1)).toMatchObject({
        productName: "TEST",
        attributes: "",
    });
    expect(comp.getNameAndDescription(line2)).toMatchObject({
        productName: "TEST 2",
        attributes: "",
    });
});

test("service fee split over several tax rates shows once with the totals", async () => {
    const store = await setupSelfPosEnv();
    // TEST (15%) and TEST 2 (25%): the fee is stored as one line per tax rate
    const order = await getFilledSelfOrder(store);
    setServiceFee(store);
    await mountWithCleanup(OrdersHistoryPage, { props: {} });

    expect(order.serviceFeeLines).toHaveLength(2);
    expect(".o_self_order_item_card").toHaveCount(2);
    expect(".o_self_service_fee").toHaveText("Service fee: $ 0.70");
});
