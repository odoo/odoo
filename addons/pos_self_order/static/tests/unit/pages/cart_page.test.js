import { test, expect } from "@odoo/hoot";
import { mountWithCleanup, contains } from "@web/../tests/web_test_helpers";
import { CartPage } from "@pos_self_order/app/pages/cart_page/cart_page";
import { setupSelfPosEnv, getFilledSelfOrder, addComboProduct } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import { animationFrame, waitFor, queryAll } from "@odoo/hoot-dom";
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
    order.preset_id = store.config.default_preset_id;
    const comp = await mountWithCleanup(CartPage, {});

    await comp.pay();
    expect(order.id).toBeOfType("number");
    expect(order.lines).toHaveLength(2);
    expect(order.lines[0].id).toBeOfType("number");
});

test("canChangeQuantity", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    order.preset_id = store.config.default_preset_id;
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
    expect(comp.getPrice(parentLine)).toBe(2125);
});

test("slots at capacity should disabled in self order", async () => {
    const store = await setupSelfPosEnv();
    store.config.company_id.country_id.state_ids = [];
    const preset = store.models["pos.preset"].get(2);
    preset.slots_per_interval = 1;

    const order = await getFilledSelfOrder(store);
    order.preset_id = preset;
    order.partner_id = false;

    await mountWithCleanup(CartPage, {});
    await Utils.clickCartButton("Order");
    await Utils.checkSlotDisabled("12:00");
});

test("expired slot blocks an unsent order but not a sent one", async () => {
    const store = await setupSelfPosEnv("mobile", "counter", "meal");
    store.config.company_id.country_id.state_ids = [];
    const order = await getFilledSelfOrder(store);
    order.preset_id = store.models["pos.preset"].get(2);
    order.partner_id = false;
    order.preset_time = luxon.DateTime.now().minus({ minutes: 1 });
    const comp = await mountWithCleanup(CartPage, {});

    // Unsent order: expired slot must be replaced
    await comp.pay();
    expect(comp.state.fillInformations).toBe(true);
    expect(order.id).not.toBeOfType("number");
    await waitFor(".select_popup_preset_info");
    expect(".select_popup_preset_info .text-danger").toHaveText(/time slot has passed/);
    expect(".select_popup_preset_info .btn-primary").toHaveClass("disabled");

    const slot = queryAll(".select_popup_preset_info .slot-select option")[2];
    await contains(".select_popup_preset_info .slot-select").select(slot.value);
    expect(".select_popup_preset_info .text-danger").toHaveCount(0);
    expect(".select_popup_preset_info .btn-primary").not.toHaveClass("disabled");

    await contains(".select_popup_preset_info .btn-primary").click();
    await animationFrame();
    expect(order.id).toBeOfType("number");

    // Sent order (pay after meal): slot passes, paying must not ask again
    order.preset_time = luxon.DateTime.now().minus({ minutes: 1 });
    await comp.pay();
    expect(comp.state.fillInformations).toBe(false);
});
