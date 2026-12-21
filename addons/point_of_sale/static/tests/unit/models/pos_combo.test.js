import { test, expect } from "@odoo/hoot";
import { setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

test("combo price remains consistent when recomputing prices", async () => {
    const store = await setupPosEnv();
    const pricelistA = store.models["product.pricelist"].get(1);
    const pricelist90 = store.models["product.pricelist"].get(3);

    const template = store.models["product.template"].get(7);
    const comboItem1 = store.models["product.combo.item"].get(1);
    const comboItem3 = store.models["product.combo.item"].get(3);

    const order = store.addNewOrder();
    order.setPricelist(pricelistA);

    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [{ combo_item_id: comboItem1, qty: 1 }],
                [{ combo_item_id: comboItem3, qty: 1 }],
            ],
            qty: 2,
        },
        order
    );

    const comboParentLine = order.lines.find(
        (l) => l.product_id.product_tmpl_id.id === template.id
    );

    expect(comboParentLine.getQuantity()).toBe(2);
    expect(comboParentLine.price_unit).toBe(0);

    const childLines = order.lines.filter((l) => l.combo_parent_id?.uuid === comboParentLine.uuid);
    expect(childLines).toHaveLength(2);

    const item1Line = childLines.find((l) => l.combo_item_id.id === 1);
    const item3Line = childLines.find((l) => l.combo_item_id.id === 3);

    expect(item1Line.getQuantity()).toBe(2);
    expect(item1Line.price_unit).toBe(100);

    expect(item3Line.getQuantity()).toBe(2);
    // item3 is in the "extra" bucket in this test's payload (regardless of its combo's actual
    // `included_qty`): it's priced like a standalone product, at its own normal sale price
    // (product 10's lst_price of 600), not the combo's `base_price` (200).
    expect(item3Line.price_unit).toBe(600);

    // Total = (0*2) + (100*2) + (600*2) = 0 + 200 + 1200 = 1400.
    // Tax 25% -> 1400 * 1.25 = 1750.
    expect(order.priceIncl).toBe(1750);

    order.setPricelist(pricelist90);

    expect(comboParentLine.price_unit).toBe(0);
    // On reprice, lines are reclassified by their combo's real `included_qty`: item1's combo
    // (included_qty=0) now falls in the "extra" bucket, priced at product 8's real price (300)
    // under the 90%-discount pricelist (300 * 0.1 = 30), instead of the fixed, pricelist-blind
    // combo.base_price(100) the old formula used.
    expect(item1Line.price_unit).toBe(30);

    expect(item3Line.price_unit).toBeGreaterThan(0);

    expect(order.priceIncl).not.toBe(750);
    expect(order.priceIncl).toBeGreaterThan(0);
});

test("combo child attribute extra price is kept when recomputing prices", async () => {
    const store = await setupPosEnv();
    // "Sprinkles", a `no_variant` value of "Ice Cream" (product 53)
    store.models["product.template.attribute.value"].get(11).price_extra = 1.4;
    const comboItem = store.models["product.combo.item"].get(3);
    comboItem.product_id = store.models["product.product"].get(53);
    const template = store.models["product.template"].get(7);

    const order = store.addNewOrder();
    order.setPricelist(false);
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [
                    {
                        combo_item_id: comboItem,
                        qty: 1,
                        configuration: { attribute_value_ids: [11] },
                    },
                ],
                [],
            ],
            qty: 1,
        },
        order
    );
    const childLine = order.lines.find((l) => l.combo_item_id?.id === comboItem.id);
    expect(childLine.price_unit).toBe(101.4);
    const totalBefore = order.priceIncl;

    // e.g. switching to a preset without pricelist
    order.setPricelist(false);

    expect(childLine.price_unit).toBe(101.4);
    expect(order.priceIncl).toBe(totalBefore);
});
