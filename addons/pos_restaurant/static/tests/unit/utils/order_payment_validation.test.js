import { expect, test } from "@odoo/hoot";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

definePosModels();

test("order paid with an adjustable payment waits for its tip when another screen is shown", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].get(2));
    expect(order.payment_ids[0].canBeAdjusted()).toBe(true);
    patchWithCleanup(OrderPaymentValidation.prototype, {
        get nextPage() {
            return { page: "LoginScreen", params: {} };
        },
    });

    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();

    expect(order.state).toBe("paid");
    expect(order.getScreenData()).toEqual({
        name: "TipScreen",
        props: { orderUuid: order.uuid },
    });
    expect(store.router.state.current).toBe("LoginScreen");
});
