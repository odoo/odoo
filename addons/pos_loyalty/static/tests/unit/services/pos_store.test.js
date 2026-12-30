import { test, describe, expect } from "@odoo/hoot";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

describe("loadCode", () => {
    // CARD001 belongs to partner 1 and its program 1 is restricted to pricelist 1.
    // CARD002 belongs to partner 1 and expired yesterday.
    const setupOrder = async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        order.setPricelist(models["product.pricelist"].get(1));
        return { store, models, order };
    };

    test("accepts a valid code", async () => {
        const { store, models } = await setupOrder();
        store.setPartnerToCurrentOrder(models["res.partner"].get(1));
        expect(await store.loadCode("CARD001")).toBe("");
    });

    test("rejects an expired card", async () => {
        const { store, models } = await setupOrder();
        store.setPartnerToCurrentOrder(models["res.partner"].get(1));
        expect(await store.loadCode("CARD002")).toBe(
            'The card "CARD002" has expired and can no longer be used.'
        );
    });

    test("rejects a code already applied to the order", async () => {
        const { store } = await setupOrder();
        await store.applyCode("CARD001");
        expect(await store.loadCode("CARD001")).toBe(
            'The code "CARD001" has already been applied to this order.'
        );
    });

    test("rejects a code whose program doesn't allow the order's pricelist", async () => {
        const { store, models, order } = await setupOrder();
        order.setPricelist(models["product.pricelist"].get(2));
        expect(await store.loadCode("CARD001")).toBe(
            'The code "CARD001" is not valid for the current pricelist. Change the pricelist and try again.'
        );
    });

    test("rejects a card belonging to another customer", async () => {
        const { store, models } = await setupOrder();
        store.setPartnerToCurrentOrder(models["res.partner"].get(3));
        expect(await store.loadCode("CARD001")).toBe(
            'The card "CARD001" belongs to another customer and cannot be used on this order.'
        );
    });
});
