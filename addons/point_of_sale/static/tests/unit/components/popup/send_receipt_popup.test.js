import { expect, test, waitFor } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder, mountPosDialog, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { SendReceiptPopup } from "@point_of_sale/app/components/popups/send_receipt_popup/send_receipt_popup";

definePosModels();

async function mountPopupForPartnerWithPhone() {
    const formattedPhoneRead = Promise.withResolvers();
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const partner = store.models["res.partner"].get(3);
    partner.update({ phone: "0470123456" });
    order.setPartner(partner);
    patchWithCleanup(SendReceiptPopup.prototype, { showPhoneInput: () => true });
    onRpc("res.partner", "read", () => formattedPhoneRead.promise);

    await mountPosDialog(SendReceiptPopup, { order, close: () => {} });
    await waitFor(".send-receipt-phone-input");
    expect(".send-receipt-phone-input").toHaveValue("0470123456");
    return { partner, formattedPhoneRead };
}

test("phone input shows the partner phone formatted once it is loaded", async () => {
    const { partner, formattedPhoneRead } = await mountPopupForPartnerWithPhone();

    formattedPhoneRead.resolve([{ id: partner.id, phone_formatted: "+32 470 12 34 56" }]);
    await animationFrame();
    expect(".send-receipt-phone-input").toHaveValue("+32 470 12 34 56");
});

test("phone input keeps the partner phone when the partner was deleted on the server", async () => {
    const { formattedPhoneRead } = await mountPopupForPartnerWithPhone();

    formattedPhoneRead.resolve([]);
    await animationFrame();
    expect(".send-receipt-phone-input").toHaveValue("0470123456");
});
