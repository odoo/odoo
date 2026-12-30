import { test, expect } from "@odoo/hoot";
import { setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

test("Nested Pricelists with different currencies", async () => {
    const store = await setupPosEnv();

    const mxn = store.models["res.currency"].create({
        name: "MXN",
        symbol: "MX$",
        position: "before",
        rounding: 0.01,
        rate: 2.0,
        decimal_places: 2,
    });

    // POS uses MXN
    store.config.update({ currency_id: mxn });

    // Base pricelist in USD: +10 USD surcharge on list_price
    const usd = store.models["res.currency"].get(1);
    const basePricelist = store.models["product.pricelist"].create({
        name: "USD Pricelist",
        currency_id: usd,
    });
    const baseRule = store.models["product.pricelist.item"].create({
        pricelist_id: basePricelist,
        compute_price: "discount",
        base: "list_price",
        price_discount: 0,
        price_surcharge: 10,
    });
    basePricelist.update({ item_ids: [baseRule] });

    // POS pricelist in MXN: based on USD pricelist + 25% discount
    const posPricelist = store.models["product.pricelist"].create({
        name: "MXN Pricelist",
        currency_id: mxn,
    });
    const posRule = store.models["product.pricelist.item"].create({
        pricelist_id: posPricelist,
        compute_price: "discount",
        price_discount: 25,
        base: "pricelist",
        base_pricelist_id: basePricelist,
    });
    posPricelist.update({ item_ids: [posRule] });

    const productTemplate = store.models["product.template"].create({
        name: "Test Product",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    // 100 MXN → 50 USD, + 10 surcharge = 60 USD → 120 MXN
    // 120 MXN - 25% = 90 MXN
    expect(product.getPrice(posPricelist, 1, 0, false, product)).toBe(90);
});

test("Pricelist: Precedence Rules (Variant > Template > Category > Global)", async () => {
    const store = await setupPosEnv();
    const pricelist = store.models["product.pricelist"].create({
        name: "Test Pricelist",
    });

    const category = store.models["product.category"].create({ name: "Test Category" });
    const productTemplate = store.models["product.template"].create({
        name: "Test Template",
        list_price: 100,
        categ_id: category,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    // 1. Global Rule
    const globalRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        compute_price: "fixed",
        fixed_price: 90,
    });
    pricelist.update({ item_ids: [globalRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(90);

    // 2. Category Rule (should win over Global)
    const categoryRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        categ_id: category,
        compute_price: "fixed",
        fixed_price: 80,
    });
    pricelist.update({ item_ids: [globalRule, categoryRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(80);

    // 3. Template Rule (should win over Category)
    const templateRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_tmpl_id: productTemplate,
        compute_price: "fixed",
        fixed_price: 70,
    });
    pricelist.update({ item_ids: [globalRule, categoryRule, templateRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(70);

    // 4. Variant Rule (should win over Template)
    const variantRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_id: product,
        compute_price: "fixed",
        fixed_price: 60,
    });
    pricelist.update({ item_ids: [globalRule, categoryRule, templateRule, variantRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(60);
});

test("Pricelist: Min Quantity logic", async () => {
    const store = await setupPosEnv();
    const pricelist = store.models["product.pricelist"].create({
        name: "Qty Pricelist",
    });

    const productTemplate = store.models["product.template"].create({
        name: "Qty Product",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    const ruleSmall = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_id: product,
        compute_price: "fixed",
        fixed_price: 50,
        min_quantity: 0,
    });
    const ruleLarge = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_id: product,
        compute_price: "fixed",
        fixed_price: 20,
        min_quantity: 10,
    });

    pricelist.update({ item_ids: [ruleSmall, ruleLarge] });

    // Qty 1 -> should use ruleSmall (50)
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(50);
    // Qty 10 -> should use ruleLarge (20)
    expect(product.getPrice(pricelist, 10, 0, false, product)).toBe(20);
    // Qty 15 -> should use ruleLarge (20)
    expect(product.getPrice(pricelist, 15, 0, false, product)).toBe(20);
});

test("Pricelist: Nested Pricelists (Pricelist of Pricelist)", async () => {
    const store = await setupPosEnv();

    // Base Pricelist: -10% discount
    const basePricelist = store.models["product.pricelist"].create({
        name: "Base Pricelist",
    });
    const baseRule = store.models["product.pricelist.item"].create({
        pricelist_id: basePricelist,
        compute_price: "discount",
        price_discount: 10,
        base: "list_price",
    });
    basePricelist.update({ item_ids: [baseRule] });

    // Nested Pricelist: Base + another -5$ surcharge
    const nestedPricelist = store.models["product.pricelist"].create({
        name: "Nested Pricelist",
    });
    const nestedRule = store.models["product.pricelist.item"].create({
        pricelist_id: nestedPricelist,
        compute_price: "discount", // discount to use base + surcharge
        base: "pricelist",
        base_pricelist_id: basePricelist,
        price_surcharge: 5,
    });
    nestedPricelist.update({ item_ids: [nestedRule] });

    const productTemplate = store.models["product.template"].create({
        name: "Nested Test Product",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    // Calculation: (100 - 10%) + 5 = 90 + 5 = 95
    expect(product.getPrice(nestedPricelist, 1, 0, false, product)).toBe(95);
});

test("Pricelist: rule targeting a product missing from the PoS is not applied globally", async () => {
    const store = await setupPosEnv();

    // Rules whose product/template was archived are dropped from the local data by
    // filter_local_data, but the rule itself is kept, so its raw id points to a
    // record that is not in the store.
    const archivedTmplId = 99999;
    const archivedVariantId = 99998;
    const [pricelist] = store.models.loadConnectedData({
        "product.pricelist": [
            {
                id: 90,
                name: "Orphan Rules Pricelist",
                display_name: "Orphan Rules Pricelist",
                currency_id: 1,
                item_ids: [900, 901],
            },
        ],
        "product.pricelist.item": [
            {
                id: 900,
                pricelist_id: 90,
                product_tmpl_id: archivedTmplId,
                product_id: false,
                categ_id: false,
                base: "list_price",
                compute_price: "fixed",
                fixed_price: 5,
                min_quantity: 0,
            },
            {
                id: 901,
                pricelist_id: 90,
                product_tmpl_id: archivedTmplId,
                product_id: archivedVariantId,
                categ_id: false,
                base: "list_price",
                compute_price: "fixed",
                fixed_price: 7,
                min_quantity: 0,
            },
        ],
    })["product.pricelist"];

    expect(pricelist.getGlobalRulesIds()).toEqual([]);

    const productTmpl = store.models["product.template"].get(5);
    const product = productTmpl.product_variant_ids[0];
    expect(productTmpl.getPrice(pricelist, 1, 0, false, product)).toBe(productTmpl.list_price);
});

test("Pricelist: fixed price rule still adds attribute extra price", async () => {
    const store = await setupPosEnv();
    const pricelist = store.models["product.pricelist"].create({
        name: "Fixed Price Pricelist",
    });

    const productTemplate = store.models["product.template"].create({
        name: "Test Template",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    const rule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        compute_price: "fixed",
        fixed_price: 90,
    });
    pricelist.update({ item_ids: [rule] });

    expect(product.getPrice(pricelist, 1, 15, false, product)).toBe(105);
});

test("Pricelist: fixed price rule targeting a specific variant only adds no_variant extra price", async () => {
    const store = await setupPosEnv();
    const pricelist = store.models["product.pricelist"].create({
        name: "Fixed Price Pricelist",
    });

    const productTemplate = store.models["product.template"].create({
        name: "Test Template",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 150, // 100 (list_price) + 50 (variant's own attribute extra)
    });

    const rule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_id: product,
        compute_price: "fixed",
        fixed_price: 90,
    });
    pricelist.update({ item_ids: [rule] });

    expect(product.getPrice(pricelist, 1, 15, false, product)).toBe(105);
});

test("Pricelist: fixed price with currency conversion still adds attribute extra price", async () => {
    const store = await setupPosEnv();

    const mxn = store.models["res.currency"].create({
        name: "MXN",
        symbol: "MX$",
        position: "before",
        rounding: 0.01,
        rate: 2.0,
        decimal_places: 2,
    });

    store.config.update({ currency_id: mxn });

    const usd = store.models["res.currency"].get(1);
    const pricelist = store.models["product.pricelist"].create({
        name: "USD Fixed Pricelist",
        currency_id: usd,
    });
    const rule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        compute_price: "fixed",
        fixed_price: 50,
    });
    pricelist.update({ item_ids: [rule] });

    const productTemplate = store.models["product.template"].create({
        name: "Test Product",
        list_price: 100,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    expect(product.getPrice(pricelist, 1, 10, false, product)).toBe(110);
});

test("Pricelist: rule whose pricelist is missing from the PoS does not break loading", async () => {
    const store = await setupPosEnv();
    const [rule] = store.models.loadConnectedData({
        "product.pricelist.item": [
            {
                id: 902,
                pricelist_id: 99997,
                product_tmpl_id: false,
                product_id: false,
                categ_id: false,
                base: "list_price",
                compute_price: "fixed",
                fixed_price: 5,
                min_quantity: 0,
            },
        ],
    })["product.pricelist.item"];

    expect(rule.pricelist_id).toBe(undefined);
});

test("Pricelist: global rules keep the order of item_ids", async () => {
    const store = await setupPosEnv();
    const globalRule = (id) => ({
        id,
        pricelist_id: 91,
        product_tmpl_id: false,
        product_id: false,
        categ_id: false,
        base: "list_price",
        compute_price: "fixed",
        fixed_price: id,
        min_quantity: 0,
    });
    const [pricelist] = store.models.loadConnectedData({
        "product.pricelist": [
            {
                id: 91,
                name: "Ordered Rules Pricelist",
                display_name: "Ordered Rules Pricelist",
                currency_id: 1,
                item_ids: [912, 999, 910, 911],
            },
        ],
        "product.pricelist.item": [globalRule(910), globalRule(911), globalRule(912)],
    })["product.pricelist"];

    expect(pricelist.getGlobalRulesIds()).toEqual([912, 910, 911]);
    const product = store.models["product.template"].get(5).product_variant_ids[0];
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(912);

    // The position cache Map must be reused across lookups while item_ids is unchanged
    const cachedMap = pricelist.itemPositionById;
    expect(pricelist.getItemPosition(store.models["product.pricelist.item"].get(910))).toBe(2);
    expect(pricelist.getItemPosition(store.models["product.pricelist.item"].get(911))).toBe(3);
    expect(pricelist.getItemPosition(store.models["product.pricelist.item"].get(912))).toBe(0);
    expect(pricelist.itemPositionById).toBe(cachedMap);

    // Replacing an item while keeping the same item_ids length rebuilds the cache and finds it
    store.models["product.pricelist.item"].get(910).delete();
    const rule913 = store.models["product.pricelist.item"].create(globalRule(913));
    expect(pricelist.raw.item_ids.length).toBe(4);
    expect(pricelist.getItemPosition(rule913)).toBe(3);
    expect(pricelist.itemPositionById).not.toBe(cachedMap);
});

test("Pricelist: rules restricted to another UoM are ignored", async () => {
    const store = await setupPosEnv();
    const units = store.models["uom.uom"].get(1);
    const packOf6 = store.models["uom.uom"].get(2);
    const pricelist = store.models["product.pricelist"].create({ name: "UoM Pricelist" });
    const productTemplate = store.models["product.template"].create({
        name: "UoM Product",
        list_price: 100,
        uom_id: units,
    });
    const product = store.models["product.product"].create({
        product_tmpl_id: productTemplate,
        lst_price: 100,
    });

    const packRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_tmpl_id: productTemplate,
        compute_price: "fixed",
        fixed_price: 50,
        uom_id: packOf6,
    });
    pricelist.update({ item_ids: [packRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(100);

    const globalRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        compute_price: "discount",
        price_discount: 10,
        base: "list_price",
    });
    pricelist.update({ item_ids: [packRule, globalRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(90);

    const unitRule = store.models["product.pricelist.item"].create({
        pricelist_id: pricelist,
        product_tmpl_id: productTemplate,
        compute_price: "fixed",
        fixed_price: 80,
        uom_id: units,
    });
    pricelist.update({ item_ids: [packRule, globalRule, unitRule] });
    expect(product.getPrice(pricelist, 1, 0, false, product)).toBe(80);
});
