import { test, expect } from "@odoo/hoot";
import { animationFrame, click, waitFor } from "@odoo/hoot-dom";
import { contains, mountWithCleanup, mockService } from "@web/../tests/web_test_helpers";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { validatePayment } from "@point_of_sale/../tests/unit/ui_utils/payment_screen_util";
import { definePosStockModels } from "../data/generate_model_definitions";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { renderReceipt } from "@point_of_sale/../tests/unit/receipt_utils";

definePosStockModels();

test("Print stock report on validation", async () => {
    mockService("action", {
        doAction: async (action) => expect.step(action.report_name),
    });
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.picking_type_id.has_stock_reports_to_print = true;

    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const firstPm = store.models["pos.payment.method"].getFirst();
    await comp.addNewPaymentLine(firstPm);
    await validatePayment(comp);
    expect.verifySteps(["stock.report_return_document"]);
});

test("Do not print stock report if not configured", async () => {
    mockService("action", {
        doAction: async (action) => expect.step(action.report_name),
    });
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);

    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const firstPm = store.models["pos.payment.method"].getFirst();
    await comp.addNewPaymentLine(firstPm);
    await validatePayment(comp);
    expect(order.picking_type_id.has_stock_reports_to_print).toBeEmpty();
    expect.verifySteps([]);
});

async function scheduleOrder(choice) {
    await click(".button:contains('Schedule for later')");
    await waitFor(".modal");
    await click(`.modal button:contains('${choice}')`);
    await click(".modal button:contains('Confirm')");
    await animationFrame();
}

test("Schedule an order for pickup later", async () => {
    const store = await setupPosEnv();
    store.config.ship_later = true;
    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].getFirst());
    await mountWithCleanup(PaymentScreen, { props: { orderUuid: order.uuid } });
    const validation = new OrderPaymentValidation({ pos: store, orderUuid: order.uuid });

    await click(".button:contains('Schedule for later')");
    await contains(".modal .shipping-date-selector input").clear();
    expect(".modal .shipping-date-selector input").toHaveClass("is-invalid");
    expect(".modal button:contains('Confirm')").not.toBeEnabled();
    await click(".modal .btn-close");
    await animationFrame();

    await scheduleOrder("Pick up later");
    expect(".partner-button.btn-primary").toHaveCount(1); // customer required
    order.setPartner(store.models["res.partner"].get(3)); // no address
    expect(order.pickup_later).toBe(true);
    expect(renderReceipt(store, order).ticket).toHaveText(/Expected pickup/);
    expect(await validation.isOrderValid(false)).toBe(true);

    await click(".button:contains('Schedule for later')");
    await contains(".modal button:contains('Cancel')").click();
    expect(order.shipping_date).toBe(undefined);
    expect(order.pickup_later).toBe(false);

    await scheduleOrder("Ship later");
    expect(order.pickup_later).toBe(false);
    expect(await validation.isOrderValid(false)).toBe(false);
    await waitFor(".modal:contains('Incorrect address for shipping')");
});
