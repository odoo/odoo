import { expect, test, tick, describe } from "@odoo/hoot";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { getFilledOrder, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

describe.current.tags("desktop");

definePosModels();

test("validateOrder", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const product_tmpl_id = store.models["product.template"].get(8);
    await store.addLineToOrder({ product_tmpl_id, qty: 0 }, order);

    const fastPaymentMethod = order.config.fast_payment_method_ids[0];
    const validation = new OrderPaymentValidation({
        pos: store,
        orderUuid: store.getOrder().uuid,
        fastPaymentMethod: fastPaymentMethod,
    });
    await validation.validateOrder(false);
    // validateOrder launches a promise. We need to wait for its resolution.
    // tick will ensure that all microtasks like resolved promises are handled.
    // Here the promise is resolved as it is only synchronous code.
    await tick();
    expect(order.payment_ids[0].payment_method_id).toEqual(fastPaymentMethod);
    expect(order.state).toBe("paid");
    expect(order.amount_paid).toBe(595);
    expect(order.lines.length).toBe(3); // Keep lines with zero quantity
});
test("isOrderValid", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    order.setToInvoice(true);
    const validation = new OrderPaymentValidation({
        pos: store,
        orderUuid: store.getOrder().uuid,
    });
    const isOrderValid = await validation.isOrderValid(false);
    expect(order.lines).toHaveLength(0);
    expect(isOrderValid).toBe(false); // The order cannot be invoiced if the order line count is zero.
});
