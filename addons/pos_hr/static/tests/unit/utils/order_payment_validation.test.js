import { expect, test } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { onRpc } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

definePosModels();

test("locked cashiers cannot navigate to order screens", async () => {
    const store = await setupPosEnv({ setupCashier: false });
    store.setCashier(store.models["hr.employee"].get(2));
    const order = await getFilledOrder(store);
    await store.showLoginScreen();

    for (const page of ["ReceiptScreen", "FeedbackScreen", "ProductScreen"]) {
        store.navigate(page, { orderUuid: order.uuid });
        expect(store.router.state.current).toBe("LoginScreen");
    }

    store.setCashier(store.models["hr.employee"].get(2));
    store.navigate("ProductScreen", { orderUuid: order.uuid });
    expect(store.router.state.current).toBe("ProductScreen");
});

test("idle screens remain accessible without an authenticated cashier", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    store.idleTimeout[0].action();
    expect(store.getCashier()).toBe(false);
    expect(store.router.state.current).toBe("SaverScreen");

    store.navigate("LoginScreen");
    expect(store.router.state.current).toBe("LoginScreen");
    store.idleTimeout[1].action();
    expect(store.router.state.current).toBe("SaverScreen");
    expect(store.getCashier()).toBe(false);

    store.navigate("ProductScreen", { orderUuid: order.uuid });
    expect(store.router.state.current).toBe("LoginScreen");
});

test("preserves the employee when validating after locking", async () => {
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

test("finalizes in the background without opening feedback after locking", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const employee = store.getCashier();
    order.addPaymentline(store.models["pos.payment.method"].get(1));
    store.config.iface_print_auto = true;
    store.config.iface_print_skip_screen = true;
    await store.showLoginScreen();

    let submittedOrder;
    onRpc("pos.order", "sync_from_ui", ({ args }) => {
        submittedOrder = args[0].find(({ uuid }) => uuid === order.uuid);
    });
    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();
    await waitUntil(() => order.state === "paid" && Boolean(submittedOrder));
    expect(submittedOrder.employee_id).toBe(employee.id);
    expect(store.router.state.current).toBe("LoginScreen");
});

test("reassigns the order to the authenticated employee validating it", async () => {
    const store = await setupPosEnv({ setupCashier: false });
    const employee = store.models["hr.employee"].get(2);
    const validatingEmployee = store.models["hr.employee"].get(3);
    store.setCashier(employee);
    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].get(1));
    store.setCashier(validatingEmployee);
    expect(order.employee_id).toBe(employee);

    let submittedOrder;
    onRpc("pos.order", "sync_from_ui", ({ args }) => {
        submittedOrder = args[0].find(({ uuid }) => uuid === order.uuid);
    });
    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();
    expect(order.state).toBe("paid");
    expect(order.employee_id).toBe(validatingEmployee);
    expect(submittedOrder.employee_id).toBe(validatingEmployee.id);
    expect(store.router.state.current).toBe("ReceiptScreen");
});

test("requires authentication when the order has no employee", async () => {
    const store = await setupPosEnv({ setupCashier: false });
    store.setCashier(store.models["hr.employee"].get(2));
    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].get(1));
    await store.showLoginScreen();
    order.employee_id = false;
    onRpc("pos.order", "sync_from_ui", () => expect.step("sync"));

    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();
    expect(order.state).toBe("draft");
    expect(Boolean(order.employee_id)).toBe(false);
    expect(store.router.state.current).toBe("LoginScreen");
    expect.verifySteps([]);

    const employee = store.models["hr.employee"].get(2);
    store.setCashier(employee);
    await new OrderPaymentValidation({ pos: store, orderUuid: order.uuid }).validateOrder();
    expect(order.state).toBe("paid");
    expect(order.employee_id).toBe(employee);
    expect.verifySteps(["sync"]);
});
