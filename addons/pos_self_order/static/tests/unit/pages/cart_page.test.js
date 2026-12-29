import { destroy, test, expect } from "@odoo/hoot";
import { queryFirst, animationFrame } from "@odoo/hoot-dom";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { CartPage } from "@pos_self_order/app/pages/cart_page/cart_page";
import { setupSelfPosEnv, getFilledSelfOrder, addComboProduct } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import * as Utils from "@pos_self_order/../tests/unit/ui_utils";

definePosSelfModels();

test("removeLine", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const line = order.lines[0];
    const comp = await mountWithCleanup(CartPage, {});

    expect(order.lines).toHaveLength(2);
    comp.removeLine(line);
    expect(order.lines).toHaveLength(1);
});

test("changeQuantity", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const line = order.lines[1];
    const comp = await mountWithCleanup(CartPage, {});

    expect(order.lines).toHaveLength(2);
    // decrease the qty of line by 1
    comp.changeQuantity(line, false);
    expect(line.qty).toBe(1);
    // decrease the qty of line again, should trigger removeLine
    comp.changeQuantity(line, false);
    expect(order.lines).toHaveLength(1);
});

test("pay", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    await comp.pay();
    expect(order.id).toBeOfType("number");
    expect(order.lines).toHaveLength(2);
    expect(order.lines[0].id).toBeOfType("number");
});

test("canChangeQuantity", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const line = order.lines[0];
    const comp = await mountWithCleanup(CartPage, {});

    expect(comp.canChangeQuantity(line)).toBe(true);
    await comp.pay();
    expect(comp.canChangeQuantity(line)).toBe(false);
});

test("totalPriceAndTax", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});
    await animationFrame();

    expect(comp.totalPriceAndTax).toEqual({ priceWithTax: 595, tax: 95 });
    store.cancelOrder();
    await store.addToCart(store.models["product.template"].get(6), 2);
    expect(comp.totalPriceAndTax).toEqual({ priceWithTax: 250, tax: 50 });
});

test("getPrice", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const [line1, line2] = order.lines;
    const comp = await mountWithCleanup(CartPage, {});

    expect(comp.getPrice(line1)).toBe(345);
    expect(comp.getPrice(line2)).toBe(250);

    // For combo parent line
    const parentLine = await addComboProduct(store);
    expect(comp.getPrice(parentLine)).toBe(500);
});

test("add note button is not shown in kiosk mode", async () => {
    const store = await setupSelfPosEnv("kiosk");
    await getFilledSelfOrder(store);
    await mountWithCleanup(CartPage, {});

    const orderNoteContainer = queryFirst(".order-note");
    expect(orderNoteContainer).toBe(null);
});

test("order note is kept and editable after changing the preset", async () => {
    const store = await setupSelfPosEnv("mobile", "counter", "each", {
        module_pos_restaurant: false,
    });
    const order = await getFilledSelfOrder(store);
    order.setPreset(store.models["pos.preset"].get(1));

    const editNote = async (note) => {
        await contains(".order-note button").click();
        await contains(".modal textarea").edit(note);
        await contains(".modal-footer button:contains(Apply)").click();
    };

    const cart = await mountWithCleanup(CartPage, {});
    await editNote("No onions");
    destroy(cart);

    order.setPreset(store.models["pos.preset"].get(10));
    const comp = await mountWithCleanup(CartPage, {});
    expect(".order-note").toHaveText(/No onions/);

    order.setGeneralCustomerNote("Old note");
    await editNote("No onions, extra napkins");
    expect(".order-note").toHaveText(/No onions, extra napkins/);
    await comp.pay();
    expect(order.general_customer_note).toBe("No onions, extra napkins");
});

test("slots at capacity should disabled in self order", async () => {
    const store = await setupSelfPosEnv();
    const preset = store.models["pos.preset"].get(2);
    preset.slots_per_interval = 1;

    const order = await getFilledSelfOrder(store);
    order.preset_id = preset;
    order.partner_id = false;

    await mountWithCleanup(CartPage, {});
    await Utils.clickCartButton("Order");
    await Utils.checkSlotDisabled("12:00");
});
