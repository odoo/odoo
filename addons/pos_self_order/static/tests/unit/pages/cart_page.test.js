import { test, expect, mockUserAgent } from "@odoo/hoot";
import { animationFrame, queryAllTexts } from "@odoo/hoot-dom";
import { contains, mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { CartPage } from "@pos_self_order/app/pages/cart_page/cart_page";
import { EatingLocationPage } from "@pos_self_order/app/pages/eating_location_page/eating_location_page";
import { setupSelfPosEnv, getFilledSelfOrder, addComboProduct, setServiceFee } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import { ChooseComboPopup } from "@pos_self_order/app/components/choose_combo_popup/choose_combo_popup";
import { NumberPopup } from "@pos_self_order/app/components/number_popup/number_popup";
import * as Utils from "@pos_self_order/../tests/unit/ui_utils";
import { createTestProduct } from "@point_of_sale/../tests/unit/utils";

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

test("pay blocked when cannot proceed", async () => {
    const store = await setupSelfPosEnv();
    await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    patchWithCleanup(store, {
        async canProceedToPay() {
            return false;
        },
        async confirmOrder() {
            expect.step("confirmOrder");
        },
    });

    await comp.pay();
    expect.verifySteps([]);
    expect(store.rpcLoading).toBe(false);
});

test("pay with a scanned table keeps the name typed by the customer", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "each");
    store.config.use_presets = true;
    const order = await getFilledSelfOrder(store);
    const table = store.models["restaurant.table"].getFirst();
    table.identifier = "test-table-identifier";
    store.router.addTableIdentifier(table);
    const comp = await mountWithCleanup(CartPage, {});

    order.preset_id = store.models["pos.preset"].get(21); // identification "name"
    order.floating_order_name = "Samuel";
    await comp.pay();
    expect(order.id).toBeOfType("number");
    expect(order.floating_order_name).toBe("Samuel");
});

test("selectTableDependingOnMode only generates a name when the customer gave none", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "each");
    const order = await getFilledSelfOrder(store);
    const table = store.models["restaurant.table"].getFirst();
    const generatedName = `Self-Order T ${table.table_number}`;
    const comp = await mountWithCleanup(CartPage, {});
    const getNameAfterSelection = (presetId, name) => {
        order.preset_id = store.models["pos.preset"].get(presetId);
        order.floating_order_name = name;
        comp.selectTableDependingOnMode(table);
        return order.floating_order_name;
    };

    // Name or address required: the typed name is kept
    expect(getNameAfterSelection(21, "Samuel")).toBe("Samuel");
    expect(getNameAfterSelection(24, "Delivery - Samuel")).toBe("Delivery - Samuel");
    expect(getNameAfterSelection(21, false)).toBe(generatedName);

    // No identification: the name follows the selected table
    expect(getNameAfterSelection(20, false)).toBe(generatedName);
    expect(getNameAfterSelection(20, "Self-Order T 999")).toBe(generatedName);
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

test("isCheckout", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    await getFilledSelfOrder(store);
    let comp = await mountWithCleanup(CartPage, {});

    expect(comp.isCheckout).toBe(true);

    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.isCheckout).toBe(false);

    history.pushState(null, "");
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.isCheckout).toBe(true);

    store.config.self_ordering_pay_after = "each";
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.isCheckout).toBe(true);

    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.isCheckout).toBe(true);
});

test.tags("mobile");
test("cart page is not affected by mobile dialog navigation", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    mockUserAgent("android");
    const order = await getFilledSelfOrder(store);
    order.general_customer_note = "First note";
    await store.sendDraftOrderToServer();

    // Simulating navigated from Landing page
    history.pushState({ fromLanding: true }, "");
    await mountWithCleanup(CartPage, {});

    expect(".product-cart-item").toBeDisplayed();
    expect(".order-price").toHaveText("Total: $ 595.00");

    await contains(".order-note").click();
    await contains("textarea").fill("Cart Page Never Dies!!");
    await contains(".modal-footer button:contains(Apply)").click();
    expect(".order-price").toHaveText("Total: $ 595.00");
    expect(".product-cart-item").toBeDisplayed();
    expect(".order-note .text-muted").toHaveText("Cart Page Never Dies!!");
});

test("totalPriceAndTax", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    await getFilledSelfOrder(store);
    let comp = await mountWithCleanup(CartPage, {});
    await animationFrame();

    expect(comp.totalPriceAndTax).toEqual({ priceWithTax: 595, tax: 95 });

    await comp.pay();
    await store.addToCart(store.models["product.template"].get(6), 2);
    expect(comp.totalPriceAndTax).toEqual({ priceWithTax: 250, tax: 50 });

    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.totalPriceAndTax).toEqual({ priceWithTax: 595, tax: 95 });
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
    await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    await Utils.clickOrderNow();
    await Utils.selectLocation("Test-Takeout");
    await Utils.clickCategory("Miscellaneous");
    await Utils.clickProduct("Coca-Cola");
    await Utils.clickBtn("Checkout");

    Utils.checkNoOrderNote();
});

test("opens combo suggestion popup and applies a direct combo", async () => {
    const store = await setupSelfPosEnv();
    const combo1 = store.models["product.combo"].get(1);

    combo1.is_upsell = false;
    combo1.included_qty = combo1.qty_max = 1;

    await store.addToCart(store.models["product.template"].get(8), 1);
    await store.addToCart(store.models["product.template"].get(10), 1);
    const comboProduct = store.models["product.template"].get(7);

    const normalLines = store.currentOrder.lines.filter((line) => !line.combo_parent_id);
    expect(normalLines).toHaveLength(2);

    const comp = await mountWithCleanup(CartPage, {});
    patchWithCleanup(store, {
        async confirmOrder() {},
    });

    patchWithCleanup(comp.dialog, {
        add(component, props) {
            expect(component).toBe(ChooseComboPopup);
            props.getPayload(props.potentialCombos[0]);
        },
    });

    await comp.pay();

    const ComboProductLines = store.currentOrder.lines.filter((line) => !line.combo_parent_id);
    expect(ComboProductLines).toHaveLength(1);
    expect(ComboProductLines[0].product_id.product_tmpl_id.id).toBe(comboProduct.id);
    expect(ComboProductLines[0].combo_line_ids).toHaveLength(2);
    expect(store.pendingComboConversion).toBe(null);
});

test("opens combo suggestion popup and applies repeated single-free combos", async () => {
    const store = await setupSelfPosEnv();
    const combo1 = store.models["product.combo"].get(1);

    combo1.is_upsell = false;
    combo1.included_qty = combo1.qty_max = 1;

    await store.addToCart(store.models["product.template"].get(8), 2);
    await store.addToCart(store.models["product.template"].get(10), 2);
    const comboProduct = store.models["product.template"].get(7);

    const comp = await mountWithCleanup(CartPage, {});
    patchWithCleanup(store, {
        async confirmOrder() {},
    });

    patchWithCleanup(comp.dialog, {
        add(component, props) {
            expect(component).toBe(ChooseComboPopup);
            props.getPayload(props.potentialCombos[1]);
        },
    });

    await comp.pay();
    await animationFrame();

    const comboProductLines = store.currentOrder.lines.filter((line) => !line.combo_parent_id);
    expect(comboProductLines).toHaveLength(2);
    expect(
        comboProductLines.every((line) => line.product_id.product_tmpl_id.id === comboProduct.id)
    ).toBe(true);
    expect(comboProductLines.map((line) => line.qty)).toEqual([1, 1]);
    expect(comboProductLines.map((line) => line.combo_line_ids.length)).toEqual([2, 2]);
    expect(store.pendingComboConversion).toBe(null);
});

test("opens combo suggestion popup and redirects upsell combos to combo selection", async () => {
    const store = await setupSelfPosEnv();
    await store.addToCart(store.models["product.template"].get(8), 1);
    await store.addToCart(store.models["product.template"].get(10), 1);
    const comboProduct = store.models["product.product"].get(7);

    const comp = await mountWithCleanup(CartPage, {});

    patchWithCleanup(comp.dialog, {
        add(component, props) {
            expect(component).toBe(ChooseComboPopup);
            props.getPayload(props.potentialCombos[0]);
        },
    });
    patchWithCleanup(comp.router, {
        navigate(route, params, options) {
            expect.step(`${route}:${params.id}:${options.redirectPage}`);
        },
    });

    expect(
        store.comboSuggestion
            .getPotentialCombos(store.currentOrder)
            .filter((combo) => combo.totalComboPrice <= combo.totalSplitedComboLinePrice)[0].product
            .id
    ).toBe(comboProduct.id);

    await comp.pay();
    await animationFrame();
    expect.verifySteps(["combo_selection:7:cart"]);
});

test("onClickBack", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    patchWithCleanup(comp.router, {
        navigate(route) {
            if (route === "product_list") {
                expect.step(`navigate:${route}`);
            }
        },
        back() {
            expect.step("back");
        },
    });
    expect(order.unsentLines.length).toBeGreaterThan(0);
    comp.onClickBack();
    expect.verifySteps(["navigate:product_list"]);

    await comp.pay();
    expect(order.unsentLines.length).toBe(0);
    comp.onClickBack();
    expect.verifySteps(["back"]);
});

test("presetButton", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    const inPreset = store.models["pos.preset"].get(1);
    store.config.self_ordering_pay_after = "each";
    store.config.use_presets = true;
    order.preset_id = inPreset;

    const expected = { label: "In" };

    // Classic
    expect(comp.presetButton).toMatchObject(expected);

    // Do not use presets
    store.config.use_presets = false;
    expect(comp.presetButton).toBe(null);

    // No preset selected
    store.config.use_presets = true;
    order.preset_id = false;
    expect(comp.presetButton).toBe(null);

    // Pay after meal, not already ordered
    order.preset_id = inPreset;
    store.config.self_ordering_pay_after = "meal";
    expect(comp.presetButton).toMatchObject(expected);

    // Pay after meal, already ordered
    await comp.pay(); // --> Clear `order.uiState.lineChanges`
    expect(comp.presetButton).toBe(null);

    // Pay after each, no unsent lines
    store.config.self_ordering_pay_after = "each";
    expect(comp.presetButton).toBe(null);
});

test("payButton", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    let comp = await mountWithCleanup(CartPage, {});

    // Meal, checkout flow, with unsent changes -> Order
    store.hasPaymentMethod = () => true;
    store.config.self_ordering_pay_after = "meal";
    expect(comp.payButton).toMatchObject({ label: "Order", disabled: false });

    // Meal, reached via My Order, with unsent changes elsewhere and a
    // payment method configured -> Pay, but disabled: the customer must
    // go through the normal checkout flow to actually submit those changes.
    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    expect(comp.payButton).toMatchObject({ label: "Pay", disabled: true });

    // Meal, via My Order, unsent changes, no payment method -> no button.
    store.hasPaymentMethod = () => false;
    expect(comp.payButton).toBe(null);

    // Meal, once the pending changes are actually sent: "Pay" (enabled) if
    // a payment method is configured, otherwise no button.
    history.pushState(null, "");
    comp = await mountWithCleanup(CartPage, {});
    store.hasPaymentMethod = () => true;
    await comp.pay();
    expect(comp.payButton).toMatchObject({ label: "Pay", disabled: false });

    store.hasPaymentMethod = () => false;
    expect(comp.payButton).toBe(null);

    // Each - payment method available
    store.config.self_ordering_pay_after = "each";
    store.hasPaymentMethod = () => true;
    expect(comp.payButton).toMatchObject({ label: "Pay" });

    // Each - no payment method with unsent lines
    store.hasPaymentMethod = () => false;
    await store.addToCart(store.models["product.template"].get(5), 1);
    expect(comp.payButton).toMatchObject({ label: "Order" });

    // Each - no payment method without unsent lines
    const save = order.lines;
    order.lines = [];
    expect(comp.payButton).toBe(null);
    order.lines = save;
});

test("OrderWidget renders back and pay buttons in the DOM", async () => {
    const store = await setupSelfPosEnv("kiosk", "counter", "each", {}, true);
    await getFilledSelfOrder(store);
    store.hasPaymentMethod = () => true;
    await mountWithCleanup(CartPage, {});

    expect(".btn-back").toHaveCount(1);
    expect(".cart").toHaveCount(1);
    expect(".cart").toHaveText("Pay");
});

test("getLineDisplayQty", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    const order = await getFilledSelfOrder(store);
    const line = order.lines[0];
    let comp = await mountWithCleanup(CartPage, {});

    comp.getLineChangeQty = () => 10;
    expect(comp.getLineDisplayQty(line)).toBe(10);

    comp.getLineChangeQty = () => false;
    expect(comp.getLineDisplayQty(line)).toBe(line.qty);

    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    order.uiState.lineChanges[line.uuid] = { qty: 10 };
    expect(comp.getLineDisplayQty(line)).toBe(10);

    delete order.uiState.lineChanges[line.uuid];
    expect(comp.getLineDisplayQty(line)).toBe(line.qty);
});

test("lines", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    const order = await getFilledSelfOrder(store);
    let comp = await mountWithCleanup(CartPage, {});
    const product12 = store.models["product.template"].get(12);

    store.config.self_ordering_pay_after = "meal";
    await comp.pay();
    await store.addToCart(product12, 4);

    const unsentLines = order.lines.filter((line) => line.product_id.id === 12);
    expect(comp.lines).toEqual(unsentLines);

    history.pushState({ fromLanding: true }, "");
    comp = await mountWithCleanup(CartPage, {});
    const sentLines = order.lines.filter((line) => line.product_id.id !== 12);
    expect(comp.lines).toEqual(sentLines);
});

test("tip persists on reload/same preset, resets on line or preset change", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    await comp.setTip(5, "fixed", 5);
    await mountWithCleanup(CartPage, {});
    expect(order.is_tipped).toBe(true);
    expect(order.tip_amount).toBe(5);
    expect(order.lines.some((l) => l.isTipLine())).toBe(true);
    comp.changeQuantity(
        order.lines.find((l) => !l.isTipLine()),
        true
    );
    expect(order.is_tipped).toBe(false);
    expect(order.lines.some((l) => l.isTipLine())).toBe(false);

    await comp.setTip(5, "fixed", 5);
    await store.addToCart(store.models["product.template"].get(6), 1);
    expect(order.is_tipped).toBe(false);
    expect(order.lines.some((l) => l.isTipLine())).toBe(false);

    // selectPreset resets tip on preset change, preserves on same preset
    const loc = await mountWithCleanup(EatingLocationPage, {});
    const [p1, p2] = [store.models["pos.preset"].get(1), store.models["pos.preset"].get(2)];
    order.setPreset(p1);
    await comp.setTip(10, "fixed", 10);
    expect(order.is_tipped).toBe(true);
    loc.selectPreset(p2);
    expect(order.is_tipped).toBe(false);
    await comp.setTip(20, "fixed", 20);
    loc.selectPreset(p2);
    expect(order.is_tipped).toBe(true);
});

test("tip can be set via percentage buttons and via numpad", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});

    // selectTipPercent: select 15% sets tip
    const expected15 = comp.tipAmountForPercent(15);
    comp.selectTipPercent(15);
    expect(order.is_tipped).toBe(true);
    expect(order.tip_amount).toBe(expected15);
    expect(order.uiState.tip).toEqual({ type: "percent", value: 15 });
    const tipLine = order.lines.find((l) => l.isTipLine());
    expect(tipLine).not.toBe(undefined);
    expect(tipLine.price_unit).toBe(expected15);
    expect(tipLine.qty).toBe(1);
    // Same percentage again toggles off
    comp.selectTipPercent(15);
    expect(order.is_tipped).toBe(false);
    expect(order.lines.some((l) => l.isTipLine())).toBe(false);

    // Custom fixed amount via numpad
    patchWithCleanup(comp.dialog, {
        add(component, props) {
            expect(component).toBe(NumberPopup);
            props.getPayload({ value: "7" });
        },
    });
    await comp.openTipNumpad();
    expect(order.is_tipped).toBe(true);
    expect(order.tip_amount).toBe(7);
    expect(order.uiState.tip).toEqual({ type: "fixed", value: 7 });
    // Zero value resets tip
    patchWithCleanup(comp.dialog, {
        add(component, props) {
            expect(component).toBe(NumberPopup);
            props.getPayload({ value: "0" });
        },
    });
    await comp.openTipNumpad();
    expect(order.is_tipped).toBe(false);
    expect(order.lines.some((l) => l.isTipLine())).toBe(false);
});

test("sendDraftOrderToServer syncs tip even when order.changes is empty (extra sync)", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);
    const comp = await mountWithCleanup(CartPage, {});
    // First sync
    expect(order.lines[0].id).toBeOfType("string");
    await store.sendDraftOrderToServer();
    expect(order.lines[0].id).toBeOfType("number");
    // Add a tip with no other changes now tip line is unsynced
    await comp.setTip(8, "fixed", 8);
    const tipLine = order.lines.find((l) => l.isTipLine());
    expect(tipLine.id).toBeOfType("string");
    // Even though order.changes is empty, hasTipLine forces a sync
    await store.sendDraftOrderToServer();
    expect(tipLine.id).toBeOfType("number"); // synced to server
    expect(order.lines.some((l) => l.isTipLine())).toBe(true);
    expect(store.models["pos.order"].length).toBe(1);
});

test("group by category: cart is sorted by category", async () => {
    const store = await setupSelfPosEnv();
    store.config.iface_group_by_categ = true;
    // Drinks comes first despite its higher id
    const food = store.models["pos.category"].get(1);
    const drinks = store.models["pos.category"].get(2);
    food.sequence = 3;
    const { template: napkins } = createTestProduct(store, { name: "Napkins", categoryId: false });
    const { template: fries } = createTestProduct(store, { name: "Fries", categoryId: food.id });
    const { template: cola } = createTestProduct(store, { name: "Cola", categoryId: drinks.id });

    await store.addToCart(napkins, 1);
    await store.addToCart(fries, 1);
    await store.addToCart(cola, 1);
    await mountWithCleanup(CartPage, {});

    // Uncategorized products come last
    expect(queryAllTexts(".product-cart-item .text-break.fs-4")).toEqual([
        "Cola",
        "Fries",
        "Napkins",
    ]);
});

test("delivery line does not depend on the service fee nor the tip", async () => {
    const store = await setupSelfPosEnv("mobile");
    const { variant: deliveryProduct } = createTestProduct(store, { name: "Delivery", price: 5 });
    const { variant: feeProduct } = createTestProduct(store, { name: "Service Fee", price: 0 });
    const { template: product } = createTestProduct(store, { name: "Pizza", price: 46 });
    const preset = store.models["pos.preset"].get(24);
    preset.update({
        delivery_product_id: deliveryProduct,
        delivery_product_price: 5,
        free_delivery_min_amount: 50,
        service_fee: true,
        service_fee_product_id: feeProduct,
        service_fee_type: "percent",
        service_fee_amount: 0.1,
        service_fee_based_on: "pre_discount",
    });
    await store.addToCart(product, 1);
    const order = store.currentOrder;
    order.preset_id = preset;

    const comp = await mountWithCleanup(CartPage, {});
    await animationFrame();

    // 46 is below the free delivery threshold: the 10% service fee (4.6) would
    // reach it, but it does not count toward it.
    const deliveryLines = () => order.lines.filter((l) => l.isDeliveryLine);
    expect(deliveryLines()).toHaveLength(1);
    // The fee is computed on the pizza alone, not on the pizza and the delivery.
    expect(order.serviceFeeLines).toHaveLength(1);
    expect(order.serviceFeeLines[0].price_unit).toBeCloseTo(4.6);

    // Nothing moves anymore: the delivery line and the fee settled.
    await animationFrame();
    expect(deliveryLines()).toHaveLength(1);
    expect(order.serviceFeeLines[0].price_unit).toBeCloseTo(4.6);

    // 46 + 6.9 of tip would reach the threshold too, but the tip does not count either.
    comp.selectTipPercent(15);
    await animationFrame();
    expect(comp.tipAmount).toBeCloseTo(6.9);
    expect(store._shouldDeliveryBeFree()).toBe(false);
    expect(deliveryLines()).toHaveLength(1);
    expect(order.serviceFeeLines[0].price_unit).toBeCloseTo(4.6);
});

test("service fee split over several tax rates shows once above the total", async () => {
    const store = await setupSelfPosEnv();
    // TEST (15%) and TEST 2 (25%): the fee is stored as one line per tax rate
    const order = await getFilledSelfOrder(store);
    setServiceFee(store);
    await mountWithCleanup(CartPage, {});

    expect(order.serviceFeeLines).toHaveLength(2);
    expect(".product-cart-item").toHaveCount(2);
    expect(".o_self_service_fee").toHaveText("Service fee: $ 0.70");
});

test("service fee on a single tax rate shows above the total", async () => {
    const store = await setupSelfPosEnv();
    await store.addToCart(store.models["product.template"].get(5), 1);
    setServiceFee(store);
    await mountWithCleanup(CartPage, {});

    expect(store.currentOrder.serviceFeeLines).toHaveLength(1);
    expect(".product-cart-item").toHaveCount(1);
    expect(".o_self_service_fee").toHaveText("Service fee: $ 0.70");
});

test("no service fee row without a service fee", async () => {
    const store = await setupSelfPosEnv();
    await getFilledSelfOrder(store);
    await mountWithCleanup(CartPage, {});

    expect(".o_self_service_fee").toHaveCount(0);
});
