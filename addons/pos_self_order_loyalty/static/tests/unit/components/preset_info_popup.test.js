import { test, expect } from "@odoo/hoot";
import { mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { PresetInfoPopup } from "@pos_self_order/app/components/preset_info_popup/preset_info_popup";
import { getFilledSelfOrder, setupSelfPosEnv } from "@pos_self_order/../tests/unit/utils";
import { definePosSelfModels } from "@pos_self_order/../tests/unit/data/generate_model_definitions";

definePosSelfModels();

test("an identified customer stays the order's customer on a preset asking a name", async () => {
    const store = await setupSelfPosEnv("mobile");
    store.config.company_id.country_id.state_ids = [];
    store.config.company_id.country_id.phone_code = 1;
    const order = await getFilledSelfOrder(store);
    const preset = store.models["pos.preset"].get(1);
    preset.identification = "name";
    order.preset_id = preset;

    const customer = store.models["res.partner"].get(1);
    store.setIdentifiedPartner(customer);
    order.partner_id = customer;

    // The base form would create a contact from the phone and make it the order's customer
    onRpc("/pos-self-order/validate-partner", () => {
        expect.step("validate-partner");
        return {};
    });
    let payload;
    const comp = await mountWithCleanup(PresetInfoPopup, {
        props: { close: () => {}, getPayload: (data) => (payload = data) },
    });
    comp.state.name = "Takeout name";
    comp.state.phoneLocal = "2025551234";
    await comp.setInformations();

    expect.verifySteps([]);
    expect(order.partner_id).toBe(customer);
    expect(order.floating_order_name).toBe("Takeout name");
    // The phone still reaches the order for its notifications
    expect(payload.phone).toBe("+12025551234");
});
