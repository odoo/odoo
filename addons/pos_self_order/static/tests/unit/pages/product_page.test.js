import { describe, test, expect, click, animationFrame } from "@odoo/hoot";
import { freezeTime, queryAll, queryOne } from "@odoo/hoot-dom";
import { findComponent, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { ProductInterface } from "@pos_self_order/app/components/product_interface/product_interface";
import { ProductPage } from "@pos_self_order/app/pages/product_page/product_page";
import { setupSelfPosEnv } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import * as Utils from "@pos_self_order/../tests/unit/ui_utils";

definePosSelfModels();

test("changeQuantity and isProductAvailable", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const product = models["product.template"].get(5);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate: product } });

    expect(comp.state.qty).toBe(1);
    expect(comp.isProductAvailable()).toBe(true);

    comp.changeQuantity(true);
    expect(comp.state.qty).toBe(2);
    comp.changeQuantity(false);
    expect(comp.state.qty).toBe(1);
    // Quantity should not decrease below 1
    comp.changeQuantity(false);
    expect(comp.state.qty).toBe(1);
});

test("getProductPrice", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const product = models["product.template"].get(5);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate: product } });

    expect(comp.getProductPrice()).toBe(115);
    comp.state.qty = 4;
    expect(comp.getProductPrice()).toBe(460);

    store.config.iface_tax_included = "subtotal";
    comp.state.qty = 1;
    expect(comp.getProductPrice()).toBe(100);
    comp.state.qty = 4;
    expect(comp.getProductPrice()).toBe(400);
});

test("getProductPrice uses getTaxDetails with order fiscal position", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const order = store.currentOrder;
    const productTemplate = models["product.template"].get(5);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });
    const outPreset = models["pos.preset"].get(2);
    const fpStrip = models["account.fiscal.position"].get(2);

    store.config.default_fiscal_position_id = false;
    outPreset.fiscal_position_id = fpStrip;
    order.setPreset(outPreset);

    const price = productTemplate.getPrice(
        order.pricelist_id,
        1,
        0,
        false,
        productTemplate.product_variant_ids[0]
    );
    const taxDetails = productTemplate.getTaxDetails({
        overridedValues: {
            price,
            fiscalPosition: order.fiscal_position_id,
            quantity: comp.state.qty,
        },
    });

    expect(comp.getProductPrice()).toBe(taxDetails.total_included);
    expect(comp.getProductPrice()).toBe(100);

    const taxDetailsWithoutFp = productTemplate.getTaxDetails({
        overridedValues: {
            price,
            fiscalPosition: false,
            quantity: comp.state.qty,
        },
    });
    expect(taxDetailsWithoutFp.total_included).toBe(115);
});

test("getProductPrice matches cart line after take-out preset", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const order = store.currentOrder;
    const productTemplate = models["product.template"].get(5);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });
    const outPreset = models["pos.preset"].get(2);
    const fpStrip = models["account.fiscal.position"].get(2);

    store.config.default_fiscal_position_id = false;
    outPreset.fiscal_position_id = fpStrip;
    order.setPreset(outPreset);

    expect(comp.getProductPrice()).toBe(100);

    await store.addToCart(productTemplate, 1);
    const line = order.lines.at(-1);
    expect(line.displayPrice).toBe(comp.getProductPrice());
});

describe("getProductPrice with variants", () => {
    test("With a single-value attribute line", async () => {
        const store = await setupSelfPosEnv();
        const productTemplate = store.models["product.template"].get(152);
        const variant = store.models["product.product"].get(153);
        productTemplate.self_order_available = true;
        variant.update({ product_tmpl_id: productTemplate });
        const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });

        await click(".self_order_attribute_selection button");
        expect(comp.getProductPrice()).toBe(20);
    });

    test("With attribute create_variant='always'", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;

        const productTemplate = models["product.template"].get(101);
        const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });

        expect(comp.getProductPrice()).toBe(10);

        // select the second variant.
        await Utils.selectNthAttributeValue(2);
        expect(comp.getProductPrice()).toBe(15);

        // that variant price changes with a different pricelist.
        comp.selfOrder.currentOrder.pricelist_id = models["product.pricelist"].get(101);
        expect(comp.getProductPrice()).toBe(20);
    });

    test("With attribute create_variant='no_variant'", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;

        const productTemplate = models["product.template"].get(102);
        const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });

        expect(comp.getProductPrice()).toBe(200);

        // select the normal variant, no extra price
        await Utils.selectNthAttributeValue(1);
        expect(comp.getProductPrice()).toBe(200);

        // select the second variant, with price extra of 10
        await Utils.selectNthAttributeValue(2);
        expect(comp.getProductPrice()).toBe(210);

        comp.selfOrder.currentOrder.pricelist_id = models["product.pricelist"].get(101);
        await Utils.selectNthAttributeValue(1);
        expect(comp.getProductPrice()).toBe(150);
    });

    test("With mixed attribute `create_variant`", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;

        const productTemplate = models["product.template"].get(103);
        const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });

        expect(comp.getProductPrice()).toBe(100);

        // select Size S
        await Utils.selectNthAttributeValue(1, "Size");
        expect(comp.getProductPrice()).toBe(100);
        // select Size M (price_extra 5)
        await Utils.selectNthAttributeValue(2, "Size");
        expect(comp.getProductPrice()).toBe(105);

        // select Packaging Standard
        await Utils.selectNthAttributeValue(1, "Packaging");
        expect(comp.getProductPrice()).toBe(105);
        // select Packaging Gift (price_extra 10)
        await Utils.selectNthAttributeValue(2, "Packaging");
        expect(comp.getProductPrice()).toBe(115);
    });
});

test("product image follows the selected variant", async () => {
    const store = await setupSelfPosEnv();
    const productTemplate = store.models["product.template"].get(101);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });
    const productInterface = findComponent(comp, (c) => c instanceof ProductInterface);

    await Utils.selectNthAttributeValue(2);
    expect(productInterface.getImageUrl()).toMatch(/product\.product\/102\//);

    await Utils.selectNthAttributeValue(1);
    expect(productInterface.getImageUrl()).toMatch(/product\.product\/101\//);
});

test("product image and price stay those of the template until a variant is selected", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const productTemplate = models["product.template"].get(103);
    models["product.attribute"].get(101).create_variant = "always";
    const [sizeM, standard] = models["product.template.attribute.value"].readMany([102, 103]);
    models["product.product"].get(105).update({
        product_template_attribute_value_ids: [sizeM, standard],
        product_template_variant_value_ids: [sizeM, standard],
    });
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });
    const productInterface = findComponent(comp, (c) => c instanceof ProductInterface);

    expect(productInterface.getImageUrl()).toMatch(/product\.template\/103\//);

    await Utils.selectNthAttributeValue(2, "Size");
    expect(productInterface.getImageUrl()).toMatch(/product\.template\/103\//);
    expect(comp.getProductPrice()).toBe(100);

    await Utils.selectNthAttributeValue(1, "Packaging");
    expect(productInterface.getImageUrl()).toMatch(/product\.product\/105\//);
    expect(comp.getProductPrice()).toBe(105);
});

test("isAddToCartEnabled", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const product = models["product.template"].get(5);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate: product } });

    // Product unavailability
    product.self_order_available = false;
    expect(comp.isAddToCartEnabled()).toBe(false);
});

test("deleted variant cannot be added to the cart", async () => {
    const store = await setupSelfPosEnv();
    const productTemplate = store.models["product.template"].get(101);
    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate } });

    await click(".self_order_attribute_selection div:nth-child(1) button");
    expect(comp.isAddToCartEnabled()).toBe(true);
    expect(".o_self_footer .alert-warning").toHaveCount(0);

    store.models["product.product"].get(102).delete();
    await click(".self_order_attribute_selection div:nth-child(2) button");
    await animationFrame();
    expect(comp.isDeletedCombination()).toBe(true);
    expect(comp.isAddToCartEnabled()).toBe(false);
    expect(".o_self_footer .alert-warning").toHaveText("This combination does not exist.");

    await store.addToCart(productTemplate, 1, "", comp.getSelectedAttributesValues());
    expect(store.currentOrder.lines).toHaveLength(0);
});

test("hide attribute with single 'is_custom' value", async () => {
    const store = await setupSelfPosEnv();
    const product = store.models["product.template"].get(51);
    const attributeLines = product.attribute_line_ids;
    const comp = await mountWithCleanup(ProductPage, {
        props: { productTemplate: product },
    });
    const attributeHelper = comp.state.selectedValues[product.id];
    expect(attributeLines.length).toBeGreaterThan(attributeHelper.availableAttributes.size);
    expect(comp.isAddToCartEnabled()).toBe(false);
    attributeHelper.selectAttribute(
        attributeLines[0],
        attributeLines[0].product_template_value_ids[1]
    );
    expect(comp.isAddToCartEnabled()).toBe(true);
});

test("multi attributes are optional and can be selected together", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const product = models["product.template"].get(102);
    const attribute = models["product.attribute"].create({
        id: 201,
        name: "Attribute 1",
        display_type: "multi",
        template_value_ids: [],
        attribute_line_ids: [],
        create_variant: "no_variant",
    });
    const attributeValue1 = models["product.template.attribute.value"].create({
        id: 201,
        attribute_id: attribute,
        price_extra: 0,
        name: "Attribute Val 1",
        is_custom: false,
        html_color: false,
        image: false,
        excluded_value_ids: [],
    });
    const attributeValue2 = models["product.template.attribute.value"].create({
        id: 202,
        attribute_id: attribute,
        price_extra: 0,
        name: "Attribute Val 2",
        is_custom: false,
        html_color: false,
        image: false,
        excluded_value_ids: [],
    });
    const attributeLine = models["product.template.attribute.line"].create({
        id: 201,
        attribute_id: attribute,
        product_template_value_ids: [["link", attributeValue1, attributeValue2]],
    });
    product.update({ attribute_line_ids: [["set", attributeLine]] });

    const comp = await mountWithCleanup(ProductPage, { props: { productTemplate: product } });

    Utils.checkAttributeIsOptional("Attribute 1");
    Utils.checkAttributeValueCount(2);
    Utils.checkAttributeGroupHasValues(["Attribute Val 1", "Attribute Val 2"]);
    expect(comp.isAddToCartEnabled()).toBe(true);

    await Utils.selectAttributeValue("Attribute Val 1");
    await Utils.selectAttributeValue("Attribute Val 2");

    expect(comp.getSelectedAttributesValues()).toEqual([201, 202]);
});

test("adding a product with attributes to the cart flies its card to the cart total", async () => {
    const store = await setupSelfPosEnv(
        "mobile",
        "counter",
        "each",
        { use_presets: false, available_preset_ids: [] },
        true
    );
    await Utils.clickOrderNow();
    queryOne(".o_self_product_card:contains('Desk Organizer')").scrollIntoView();
    await animationFrame();
    await Utils.clickProduct("Desk Organizer");
    await Utils.setupAttribute([
        { name: "Size", value: "M" },
        { name: "Fabric", value: "Leather" },
        { name: "Colour", value: "White" },
    ]);
    freezeTime();
    await Utils.clickBtn("Add to cart");
    await Utils.page.isProductList();
    expect(store.productTmplIdToFlyToCart).toBe(null);
    const flyingCards = queryAll(
        ".position-fixed > .o_self_product_card:contains('Desk Organizer')",
        { root: document.body }
    );
    expect(flyingCards).toHaveLength(1);
    flyingCards[0].parentElement.remove();
});
