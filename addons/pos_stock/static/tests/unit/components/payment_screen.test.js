import { test, expect } from "@odoo/hoot";
import { mountWithCleanup, mockService } from "@web/../tests/web_test_helpers";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { validatePayment } from "@point_of_sale/../tests/unit/ui_utils/payment_screen_util";
import { definePosStockModels } from "../data/generate_model_definitions";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

definePosStockModels();

test.tags("desktop");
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

test.tags("desktop");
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
