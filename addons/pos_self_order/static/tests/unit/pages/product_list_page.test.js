import { animationFrame, expect, queryOne, test } from "@odoo/hoot";
import { Component, signal, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { ProductListPage } from "@pos_self_order/app/pages/product_list_page/product_list_page";
import { setupSelfPosEnv, getFilledSelfOrder } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import * as Utils from "@pos_self_order/../tests/unit/ui_utils";

definePosSelfModels();

test("selectProduct", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    const models = store.models;
    await Utils.clickOrderNow();
    await Utils.selectLocation("Dine in");
    await Utils.clickProduct("TEST");
    expect(store.currentOrder.lines).toHaveLength(1);
    expect(store.currentOrder.lines[0].product_id.id).toBe(5);

    // Combo Product
    const comboProduct = models["product.template"].get(7);
    comboProduct.combo_ids = [2];
    await Utils.clickCategory("Category 2");
    await Utils.clickProduct("Product combo");
    expect(store.currentOrder.lines).toHaveLength(1);
    await Utils.clickBackFromProduct();

    // Combo Product with one choice
    models["product.combo.item"].get(3).delete();
    await Utils.clickProduct("Product combo");
    expect(store.currentOrder.lines).toHaveLength(3);
});

test("kiosk without any available category", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    store.models["product.template"].getAll().forEach((p) => (p.self_order_available = false));
    const comp = await mountWithCleanup(ProductListPage, {});
    expect(comp.topCategories).toHaveLength(0);
    expect(comp.productCategories).toHaveLength(0);
});

test("getSubCategories and selectCategory", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    const models = store.models;
    expect(store.currentCategory.id).toBe(1);
    const comp = await mountWithCleanup(ProductListPage, {});

    expect(store.currentCategory.id).toBe(1);
    expect(comp.state.selectedCategory.id).toBe(1);
    expect(comp.getSubCategories()).toHaveLength(0);

    // If parent is category selected
    const foodCatg = models["pos.category"].get(3);
    comp.selectCategory(foodCatg);
    expect(comp.state.selectedCategory.id).toBe(3);
    expect(comp.getSubCategories()).toHaveLength(2);
    expect(comp.getSubCategories().map((c) => c.id)).toEqual([4, 5]);

    // If child-catg is category selected
    const pizzaCatg = models["pos.category"].get(5);
    comp.selectCategory(pizzaCatg);
    expect(comp.state.selectedCategory.id).toBe(5);
    expect(comp.getSubCategories()).toHaveLength(2);
    expect(comp.getSubCategories().map((c) => c.id)).toEqual([4, 5]);

    // Child category without any self order available product is hidden
    // Burger (id=4) only contains the "Bacon burger"
    models["product.template"].get(12).self_order_available = false;
    store.computeAvailableCategories();
    comp.selectCategory(foodCatg);
    expect(comp.getSubCategories().map((c) => c.id)).toEqual([5]);

    // for mobile mode
    store.config.self_ordering_mode = "mobile";
    expect(comp.getSubCategories()).toHaveLength(0);
});

test("showBackButton", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(ProductListPage, {});

    expect(comp.showBackButton).toBe(false);

    order.lines = [];
    expect(comp.showBackButton).toBe(true);
});

test("backTargetPage", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(ProductListPage, {});

    // No presets configured -> always default
    store.config.use_presets = false;
    expect(comp.backTargetPage).toBe("default");

    // Presets configured, none selected yet -> let the customer pick one
    store.config.use_presets = true;
    const inPreset = store.models["pos.preset"].get(1);
    order.preset_id = false;
    expect(comp.backTargetPage).toBe("location");

    // Pay after each, preset already selected, unsent items -> still let
    // them re-pick (presetButton stays available too in this mode)
    store.config.self_ordering_pay_after = "each";
    order.preset_id = inPreset;
    expect(comp.backTargetPage).toBe("location");

    // Pay after meal, preset selected, no round sent yet -> still let them
    // re-pick
    store.config.self_ordering_pay_after = "meal";
    expect(comp.backTargetPage).toBe("location");

    // Pay after meal, a round has already been sent -> lock the preset,
    // go to landing instead of back to location
    await store.sendDraftOrderToServer();
    expect(comp.backTargetPage).toBe("default");
});

test("checkoutDisabled", async () => {
    const store = await setupSelfPosEnv();
    const comp = await mountWithCleanup(ProductListPage, {});

    expect(comp.checkoutDisabled).toBe(true);
    await getFilledSelfOrder(store);
    expect(comp.checkoutDisabled).toBe(false);
});

test("total", async () => {
    const store = await setupSelfPosEnv();
    await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(ProductListPage, {});

    store.config.iface_tax_included = "total";
    expect(comp.total).toMatchObject({ count: 5, price: 595 });

    store.config.iface_tax_included = "subtotal";
    expect(comp.total).toMatchObject({ count: 5, price: 500 });
});

test("OrderWidget renders the Discard button when there are pending changes", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    await getFilledSelfOrder(store);
    await mountWithCleanup(ProductListPage, {});

    // With pending changes, the left slot shows Discard, not Back
    expect(".btn-cancel").toHaveCount(1);
    expect(".btn-back").toHaveCount(0);
    expect(".cart").toHaveText("Checkout");
});

test("OrderWidget renders the Back button when there are no pending changes", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    const order = await getFilledSelfOrder(store);
    order.lines = [];
    await mountWithCleanup(ProductListPage, {});

    expect(".btn-back").toHaveCount(1);
    expect(".btn-cancel").toHaveCount(0);
});

test("getProducts follows favorite, pos_sequence then name", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comp = await mountWithCleanup(ProductListPage, {});
    models["product.template"].get(13).pos_sequence = 1;
    models["product.template"].get(12).pos_sequence = 2;
    models["product.template"].get(14).pos_sequence = 2;

    const foodCatg = models["pos.category"].get(3);
    expect(comp.getProducts(foodCatg).map((p) => p.id)).toEqual([13, 12, 14]);

    models["product.template"].get(14).is_favorite = true;
    expect(comp.getProducts(foodCatg).map((p) => p.id)).toEqual([14, 13, 12]);
});

test("the page can be left right after a scroll", async () => {
    await setupSelfPosEnv("mobile");
    class Parent extends Component {
        static template = xml`<ProductListPage t-if="this.isOpen()"/>`;
        static components = { ProductListPage };
        isOpen = signal(true);
    }
    const parent = await mountWithCleanup(Parent);
    expect(".o_self_product_list_page").toHaveCount(1);

    // A scroll fired while the page is being closed: the list is removed in the
    // next frame, just before the one that looks for the category in sight
    parent.isOpen.set(false);
    queryOne(".o_self_product_list_page .o_self_fade").dispatchEvent(new Event("scroll"));
    await animationFrame();
    expect(".o_self_product_list_page").toHaveCount(0);
});
