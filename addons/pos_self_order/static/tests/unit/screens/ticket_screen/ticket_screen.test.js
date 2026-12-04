import { expect, test } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPoSEnvForSelfOrder } from "@pos_self_order/../tests/unit/utils";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";

definePosModels();

test("onClickScanOrder finds the order of a dynamic QR code", async () => {
    const store = await setupPoSEnvForSelfOrder();
    const order = store.addNewOrder();
    const comp = await mountWithCleanup(TicketScreen, { props: {} });

    await comp.onClickScanOrder(
        `https://example.com/pos-self/1?order_identifier=${order.access_token}`
    );

    expect(comp.getSelectedOrder()).toBe(order);
    expect(comp.state.filter).toBe("ACTIVE_ORDERS");
});
