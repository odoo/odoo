import { expect, test } from "@odoo/hoot";
import { onRpc } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

definePosModels();

test("validating after locking keeps the employee and stays locked", async () => {
    const store = await setupPosEnv({ setupCashier: false });
    const employee = store.models["hr.employee"].get(2);
    store.setCashier(employee);
    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].get(1));
    expect(order.employee_id?.id).toBe(employee.id);
    await store.showLoginScreen();
    expect(store.getCashier()).toBe(false);
    expect(order.employee_id?.id).toBe(employee.id);

    let submittedOrder;
    onRpc("pos.order", "sync_from_ui", ({ args }) => {
        submittedOrder = args[0].find(({ uuid }) => uuid === order.uuid);
    });
    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();
    expect(order.state).toBe("paid");
    expect(submittedOrder.user_id).toBe(store.user.id);
    expect(order.employee_id?.id).toBe(employee.id);
    expect(submittedOrder.employee_id).toBe(employee.id);
    expect(store.router.state.current).toBe("LoginScreen");
});
