import { test, expect } from "@odoo/hoot";
import { animationFrame, freezeTime, queryAll, queryOne } from "@odoo/hoot-dom";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { ComboPage } from "@pos_self_order/app/pages/combo_page/combo_page";
import { setupSelfPosEnv } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import * as Utils from "@pos_self_order/../tests/unit/ui_utils";

definePosSelfModels();

test("combo choices follow the POS product sequence and is_favorite", async () => {
    const store = await setupSelfPosEnv();
    const comboProduct = store.models["product.template"].get(7);
    const [firstItem, secondItem] = comboProduct.combo_ids[0].combo_item_ids;
    firstItem.product_id.product_tmpl_id.update({ pos_sequence: 20 });
    secondItem.product_id.product_tmpl_id.update({ pos_sequence: 10 });

    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });

    expect(comp.comboItems.map((item) => item.id)).toEqual([secondItem.id, firstItem.id]);

    firstItem.product_id.product_tmpl_id.update({ is_favorite: true });
    expect(comp.comboItems.map((item) => item.id)).toEqual([firstItem.id, secondItem.id]);
});

test("onChoiceClicked and selectItem", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });

    // click selected choice
    comp.onChoiceClicked(0);
    expect(comp.state.showResume).toBeEmpty();
    expect(comp.currentChoiceState.displayAttributesOfItem).toBeEmpty();
    expect(comp.state.selectedChoiceIndex).toBe(0);

    // click next choice without seleting current
    comp.onChoiceClicked(1);
    expect(comp.state.selectedChoiceIndex).toBe(0);

    const item2 = models["product.combo.item"].get(2);
    comp.selectItem(item2);
    expect(comp.state.choices).toHaveLength(1);
    comp.onChoiceClicked(1);
    expect(comp.state.selectedChoiceIndex).toBe(1);
});

test("getComboSelection", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });
    {
        const item = models["product.combo.item"].get(2);
        comp.selectItem(item);
        const selction = comp.getComboSelection();
        expect(selction).toHaveLength(1);
        expect(selction[0].combo_item_id.id).toBe(2);
        expect(selction[0].qty).toBe(1);
    }
    {
        const item = models["product.combo.item"].get(4);
        comp.selectItem(item);
        const selction = comp.getComboSelection();
        expect(selction).toHaveLength(2);
        expect(selction[1].combo_item_id.id).toBe(4);
        expect(selction[1].qty).toBe(1);
    }
});

test("isBackVisible", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });

    expect(comp.isBackVisible()).toBe(false);
    const item = models["product.combo.item"].get(2);
    comp.selectItem(item);
    comp.next();
    expect(comp.isBackVisible()).toBe(true);
});

test("isNextEnabled", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    models["product.combo"].get(1).included_qty = 1;
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });

    expect(comp.isNextEnabled()).toBe(false);
    const item = models["product.combo.item"].get(2);
    comp.selectItem(item);
    expect(comp.isNextEnabled()).toBe(true);

    comp.next();
    expect(comp.isNextEnabled()).toBe(false);
});

test("attribute other than 'no_variant' and 'is_custom' in combo 'kiosk' mode is not allowed", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const item1 = models["product.combo.item"].get(2);
    const productWithCustomAttrvariant = models["product.product"].get(51);
    const item2 = models["product.combo.item"].create({
        combo_id: 2,
        product_id: productWithCustomAttrvariant.id,
    });
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });
    comp.selectItem(item1);
    expect(comp.isNextEnabled()).toBe(true);
    comp.next();
    comp.selectItem(item2);
    expect(comp.isNextEnabled()).toBe(true);
    expect(!!comp.hasAttribute(productWithCustomAttrvariant)).toBe(false);
});

test("'is_custom' is not configurable in combo 'kiosk' mode", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const item1 = models["product.combo.item"].get(2);
    const productWithCustomAttr = models["product.template"].get(51);
    productWithCustomAttr.attribute_line_ids = [productWithCustomAttr.attribute_line_ids[1]];
    const item2 = models["product.combo.item"].create({
        combo_id: 2,
        product_id: productWithCustomAttr.id,
    });
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });
    comp.selectItem(item1);
    expect(comp.isNextEnabled()).toBe(true);
    comp.next();
    comp.selectItem(item2);
    expect(comp.isNextEnabled()).toBe(true);
    expect(!!comp.hasAttribute(productWithCustomAttr)).toBe(false);
});

test("'is_custom' is configurable in combo 'mobile' mode", async () => {
    const store = await setupSelfPosEnv("mobile");
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    const item1 = models["product.combo.item"].get(2);
    const productWithCustomAttr = models["product.template"].get(51);
    productWithCustomAttr.attribute_line_ids = [productWithCustomAttr.attribute_line_ids[1]];
    const item2 = models["product.combo.item"].create({
        combo_id: 2,
        product_id: productWithCustomAttr.id,
    });

    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });
    comp.selectItem(item1);
    expect(comp.isNextEnabled()).toBe(true);
    comp.next();
    comp.selectItem(item2);
    expect(comp.isNextEnabled()).toBe(false);
    expect(!!comp.hasAttribute(productWithCustomAttr)).toBe(true);
});

test("getComboPrice takes quantity into account without any combo choice", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboProduct = models["product.template"].get(7);
    models["product.combo"].get(1).included_qty = 0;
    models["product.combo"].get(2).included_qty = 0;
    const comp = await mountWithCleanup(ComboPage, {
        props: { productTemplate: comboProduct },
    });

    const unitPrice = store.getProductDisplayPrice(comboProduct);
    expect(comp.getComboSelection()).toHaveLength(0);
    expect(comp.getComboPrice()).toBe(unitPrice);

    comp.state.qty = 3;
    expect(comp.getComboPrice()).toBe(unitPrice * 3);
});

test("confirmation has no separator under the last item when the last choice is skipped", async () => {
    const store = await setupSelfPosEnv(
        "mobile",
        "counter",
        "each",
        { use_presets: false, available_preset_ids: [] },
        true
    );
    const officeCombo = store.models["product.template"].get(230);
    officeCombo.combo_ids = [202, 201].map((id) => store.models["product.combo"].get(id));
    await Utils.clickOrderNow();
    await Utils.clickProduct("Office Combo");
    await Utils.clickComboProduct("Combo Product 8");
    await Utils.clickBtn("Next");
    await Utils.clickBtn("No, thanks");
    await Utils.verifyConfirmationPageShown();
    expect(".confirmation_box > div:contains('Combo Product 8')").toHaveCount(1);
    expect(".confirmation_box .border-bottom").toHaveCount(0);
});

test("adding a combo to the cart flies its card to the cart total", async () => {
    const store = await setupSelfPosEnv(
        "mobile",
        "counter",
        "each",
        { use_presets: false, available_preset_ids: [] },
        true
    );
    await Utils.clickOrderNow();
    queryOne(".o_self_product_card:contains('Test Combo')").scrollIntoView();
    await animationFrame();
    await Utils.clickProduct("Test Combo");
    await Utils.clickComboProduct("Combo Product 5");
    await Utils.clickBtn("Next");
    freezeTime();
    await Utils.clickBtn("Add to cart");
    await Utils.page.isProductList();
    expect(store.productTmplIdToFlyToCart).toBe(null);
    const flyingCards = queryAll(".position-fixed > .o_self_product_card:contains('Test Combo')", {
        root: document.body,
    });
    expect(flyingCards).toHaveLength(1);
    flyingCards[0].parentElement.remove();
});
