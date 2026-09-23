import { expect, test } from "@odoo/hoot";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

test("Foreign ID is required above the ETA threshold on an order not synced yet", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const partner = store.models["res.partner"].get(5);
    order.setPartner(partner);
    order.addPaymentline(store.config.payment_method_ids[0]);
    const validation = new OrderPaymentValidation({ pos: store, orderUuid: order.uuid });
    expect(await validation.isOrderValid(false)).toBe(false);

    partner.additional_identifiers = { EG_FID: "L898902C" };
    expect(await validation.isOrderValid(false)).toBe(true);
});
