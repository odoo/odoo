import { test, expect } from "@odoo/hoot";
import { mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { PresetInfoPopup } from "@pos_self_order/app/components/preset_info_popup/preset_info_popup";
import { setupSelfPosEnv, getFilledSelfOrder } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import { animationFrame } from "@odoo/hoot-dom";

definePosSelfModels();

test("validSelection", async () => {
    const store = await setupSelfPosEnv();
    store.config.company_id.country_id.state_ids = [];
    store.config.company_id.country_id.phone_code = 1;
    const models = store.models;

    const order = await getFilledSelfOrder(store);
    const preset = models["pos.preset"].get(10);
    order.preset_id = preset;
    const comp = await mountWithCleanup(PresetInfoPopup, {
        props: { close: () => {}, getPayload: () => {} },
    });
    // none
    preset.identification = "none";
    expect(Boolean(comp.validSelection)).toBe(true);
    // name
    preset.identification = "name";
    expect(comp.validSelection).toBeEmpty();
    comp.state.name = "Good Person";
    expect(Boolean(comp.validSelection)).toBe(true);
    // mail
    preset.mail_template_id = 21;
    expect(comp.validSelection).toBeEmpty();
    comp.state.email = "good.person@odoo.com";
    expect(Boolean(comp.validSelection)).toBe(true);
    // Partner
    preset.identification = "address";
    expect(comp.validSelection).toBeEmpty();
    comp.state.phoneLocal = "2025551234";
    comp.state.street = "21, Wonderfull Street";
    comp.state.city = "Vice City";
    comp.state.zip = "000021";
    expect(Boolean(comp.validSelection)).toBe(true);
});
<<<<<<< 2c1b87bd62c5fa8ff874d99610ef3e156dfdcd5a

test("validated partner keeps the form values locally", async () => {
    const store = await setupSelfPosEnv();
    store.config.company_id.country_id.state_ids = [];
    store.config.company_id.country_id.phone_code = 1;
    const models = store.models;

    const order = await getFilledSelfOrder(store);
    const preset = models["pos.preset"].get(10);
    preset.identification = "address";
    order.preset_id = preset;
    const comp = await mountWithCleanup(PresetInfoPopup, {
        props: { close: () => {}, getPayload: () => {} },
    });
    comp.state.name = "Demo User";
    comp.state.email = "demo@odoo.com";
    comp.state.phoneLocal = "2025551234";
    comp.state.street = "Chaussée de Namur 40";
    comp.state.city = "Ramillies";
    comp.state.zip = "1367";

    const signedPartnerId = "7-0123456789abcdef";
    onRpc("/pos-self-order/validate-partner", () => ({
        "res.partner": [{ id: signedPartnerId }],
    }));
    await comp.setInformations();

    const partner = order.partner_id;
    expect(partner.id).toBe(signedPartnerId);
    expect(partner.name).toBe("Demo User");
    expect(partner.email).toBe("demo@odoo.com");
    expect(partner.phone).toBe("+12025551234");
    expect(partner.street).toBe("Chaussée de Namur 40");
    expect(partner.city).toBe("Ramillies");
    expect(partner.zip).toBe("1367");
    expect(partner.country_id?.id).toBe(store.config.company_id.country_id.id);

    const generator = store.ticketPrinter.getGenerator({ models, order });
    const receipt = generator.generateReceiptData();
    expect(receipt.partner.name).toBe("Demo User");
    expect(receipt.partner.street).toBe("Chaussée de Namur 40");
});
||||||| 571014a09f038759db1f7afa72c4ecc613d51ef5
=======

test("selectedCountry", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const usa = store.config.company_id.country_id;
    usa.state_ids = [];
    usa.phone_code = 1;
    const canada = models["res.country"].get(234);
    canada.phone_code = 1;

    const order = await getFilledSelfOrder(store);
    const preset = models["pos.preset"].get(10);
    preset.identification = "name";
    order.preset_id = preset;

    const comp = await mountWithCleanup(PresetInfoPopup, {
        props: { close: () => {}, getPayload: () => {} },
    });
    expect(comp.selectedCountry.id).toBe(usa.id);
    expect(".input-group div.form-control").toHaveText(`${comp.flagEmoji(usa.code)} +1`, {
        inline: true,
    });
    comp.state.phoneCountryId = canada.id;
    await animationFrame();
    expect(comp.selectedCountry.id).toBe(canada.id);
    expect(".input-group div.form-control").toHaveText(`${comp.flagEmoji(canada.code)} +1`, {
        inline: true,
    });
});
>>>>>>> 3f543e15166644688d5c81dc73763c89472fb1d9
