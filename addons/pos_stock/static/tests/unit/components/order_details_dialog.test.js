import { test, expect, waitFor } from "@odoo/hoot";
import { setupPosEnv, getFilledOrder, mountPosDialog } from "@point_of_sale/../tests/unit/utils";
import { definePosStockModels } from "../data/generate_model_definitions";
import { OrderDetailsDialog } from "@point_of_sale/app/screens/ticket_screen/order_details_dialog/order_details_dialog";

const { DateTime } = luxon;

definePosStockModels();

test("Order details show the pickup date of a pickup order", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.shipping_date = DateTime.now();
    order.pickup_later = true;
    await mountPosDialog(OrderDetailsDialog, { order, editPayment: () => {}, close: () => {} });
    await waitFor(".o_dialog");
    expect(".field-details:contains('Pickup Date')").toHaveCount(1);
});
