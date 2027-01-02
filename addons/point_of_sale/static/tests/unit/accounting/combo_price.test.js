import { test, expect } from "@odoo/hoot";
import { createComboItemProduct, createComboTemplate, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

/**
 * Creates a combo product priced `price`, with one combo per base price of `basePrices`
 * (in that sequence), each combo holding a single item whose product is priced at the same
 * index of `productPrices` (0 by default).
 */
const setupCombo = async (price, basePrices, productPrices = basePrices.map(() => 0)) => {
    const store = await setupPosEnv();
    const { variant, combos } = createComboTemplate(store, {
        price,
        combos: basePrices.map((basePrice, index) => ({
            name: `Combo ${index + 1}`,
            basePrice,
            sequence: index,
            items: [
                {
                    product: createComboItemProduct(store, {
                        name: `Product ${index + 1}`,
                        price: productPrices[index],
                    }).variant,
                },
            ],
        })),
    });
    const items = combos.map((combo) => combo.combo_item_ids[0]);
    return { store, variant, items };
};

const conf = (item, qty = 1) => ({ combo_item_id: item, qty });
const round = (value) => Math.round(value * 100) / 100;
const prices = (comboItems) => comboItems.map((item) => round(item.price_unit));
const total = (comboItems) =>
    round(comboItems.reduce((acc, item) => acc + item.price_unit * item.qty, 0));

test("Price is split proportionally to the combo base prices", async () => {
    const { variant, items } = await setupCombo(100, [10, 30, 60]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([10, 30, 60]);
    expect(total(result)).toBe(100);
});

test("Rounding balance goes on the last line", async () => {
    const { variant, items } = await setupCombo(100, [1, 1, 1]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([33.33, 33.33, 33.34]);
    expect(total(result)).toBe(100);
});

test("Zero priced last line does not take the balance", async () => {
    const { variant, items } = await setupCombo(100, [1, 1, 1, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([33.33, 33.33, 33.34, 0]);
    expect(total(result)).toBe(100);
});

test("Several zero priced trailing lines do not take the balance", async () => {
    const { variant, items } = await setupCombo(10, [1, 2, 0, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([3.33, 6.67, 0, 0]);
    expect(total(result)).toBe(10);
});

test("Zero priced first line keeps a zero price", async () => {
    const { variant, items } = await setupCombo(100, [0, 1, 1, 1]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([0, 33.33, 33.33, 33.34]);
    expect(total(result)).toBe(100);
});

test("Zero priced middle line keeps a zero price", async () => {
    const { variant, items } = await setupCombo(100, [1, 0, 1, 1]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([33.33, 0, 33.33, 33.34]);
    expect(total(result)).toBe(100);
});

test("Single non zero line takes the whole price", async () => {
    const { variant, items } = await setupCombo(100, [0, 5, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([0, 100, 0]);
    expect(total(result)).toBe(100);
});

test("All zero priced lines: the first line takes the whole price", async () => {
    const { variant, items } = await setupCombo(100, [0, 0, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([100, 0, 0]);
    expect(total(result)).toBe(100);
});

test("All zero priced lines, first line with qty > 1: one unit takes the whole price", async () => {
    const { variant, items } = await setupCombo(100, [0, 0]);
    const result = variant.getComboPrice([conf(items[0], 2), conf(items[1])]);

    expect(result).toHaveLength(3);
    expect(result.map((item) => item.combo_item_id.id)).toEqual([
        items[0].id,
        items[0].id,
        items[1].id,
    ]);
    expect(result.map((item) => item.qty)).toEqual([1, 1, 1]);
    expect(prices(result)).toEqual([0, 100, 0]);
    expect(total(result)).toBe(100);
});

test("Balance line with qty > 1 is split, zero priced line after it is not", async () => {
    const { variant, items } = await setupCombo(100, [1, 1, 0]);
    const result = variant.getComboPrice([conf(items[0]), conf(items[1], 2), conf(items[2], 3)]);

    expect(result).toHaveLength(4);
    expect(result.map((item) => item.combo_item_id.id)).toEqual([
        items[0].id,
        items[1].id,
        items[1].id,
        items[2].id,
    ]);
    expect(result.map((item) => item.qty)).toEqual([1, 1, 1, 3]);
    expect(prices(result)).toEqual([33.33, 33.33, 33.34, 0]);
    expect(total(result)).toBe(100);
});

test("Lines are balanced in combo sequence, whatever the input order", async () => {
    const { variant, items } = await setupCombo(100, [1, 1, 1, 0]);
    const result = variant.getComboPrice(
        [items[3], items[1], items[0], items[2]].map((item) => conf(item))
    );

    expect(result.map((item) => item.combo_item_id.id)).toEqual(items.map((item) => item.id));
    expect(prices(result)).toEqual([33.33, 33.33, 33.34, 0]);
    expect(total(result)).toBe(100);
});

test("Zero priced combo product gives zero priced lines", async () => {
    const { variant, items } = await setupCombo(0, [1, 0, 1]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([0, 0, 0]);
    expect(total(result)).toBe(0);
});

test("Item extra price is added on top of the zero priced share", async () => {
    const { variant, items } = await setupCombo(100, [1, 0]);
    items[1].extra_price = 5;
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([100, 5]);
    expect(total(result)).toBe(105);
});

test("Extra lines are priced at their base price when free lines carry the price", async () => {
    const { variant, items } = await setupCombo(100, [1, 5, 0]);
    const result = variant.getComboPrice([conf(items[0])], [conf(items[1]), conf(items[2])]);

    expect(prices(result)).toEqual([100, 5, 0]);
    expect(total(result)).toBe(105);
});

test("Extra lines only: zero priced last extra does not take the balance", async () => {
    const { variant, items } = await setupCombo(100, [1, 1, 1, 0]);
    const result = variant.getComboPrice(
        [],
        items.map((item) => conf(item))
    );

    // base price + share of the combo price (33.33), balance on the last non zero line
    expect(prices(result)).toEqual([34.33, 34.33, 34.34, 0]);
    expect(total(result)).toBe(103);
});

test("Extra lines only, all zero priced: the first extra takes the whole price", async () => {
    const { variant, items } = await setupCombo(100, [0, 0, 0]);
    const result = variant.getComboPrice(
        [],
        items.map((item) => conf(item))
    );

    expect(prices(result)).toEqual([100, 0, 0]);
    expect(total(result)).toBe(100);
});

test("Order lines: zero priced child line stays at zero", async () => {
    const { store, variant, items } = await setupCombo(100, [1, 1, 1, 0]);
    const order = store.addNewOrder();
    order.pricelist_id = false;

    await store.addLineToOrder(
        {
            product_tmpl_id: variant.product_tmpl_id,
            payload: [items.map((item) => conf(item)), []],
            qty: 1,
        },
        order
    );

    const parentLine = order.lines.find((line) => !line.combo_parent_id);
    const childLines = order.lines.filter((line) => line.combo_parent_id);

    expect(parentLine.price_unit).toBe(0);
    expect(childLines).toHaveLength(4);
    expect(childLines.map((line) => round(line.price_unit))).toEqual([33.33, 33.33, 33.34, 0]);
});

test("Non zero combo prices take precedence over the product prices", async () => {
    const { variant, items } = await setupCombo(100, [1, 0], [0, 50]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([100, 0]);
    expect(total(result)).toBe(100);
});

test("All combo prices at zero: price is split by product price", async () => {
    const { variant, items } = await setupCombo(100, [0, 0, 0], [10, 30, 60]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([10, 30, 60]);
    expect(total(result)).toBe(100);
});

test("All combo prices at zero: zero priced first product does not take the price", async () => {
    // Jeans combo (jeans at 0) then T-shirt combo (t-shirt at 15), both combos at 0
    const { variant, items } = await setupCombo(92, [0, 0], [0, 15]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([0, 92]);
    expect(total(result)).toBe(92);
});

test("All combo prices at zero: balance on the last non zero priced product", async () => {
    const { variant, items } = await setupCombo(100, [0, 0, 0, 0], [5, 5, 5, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([33.33, 33.33, 33.34, 0]);
    expect(total(result)).toBe(100);
});

test("All combo and product prices at zero: the first line takes the whole price", async () => {
    const { variant, items } = await setupCombo(92, [0, 0], [0, 0]);
    const result = variant.getComboPrice(items.map((item) => conf(item)));

    expect(prices(result)).toEqual([92, 0]);
    expect(total(result)).toBe(92);
});

test("Extra lines only, combo prices at zero: share is split by product price", async () => {
    const { variant, items } = await setupCombo(100, [0, 0, 0], [0, 25, 75]);
    const result = variant.getComboPrice(
        [],
        items.map((item) => conf(item))
    );

    expect(prices(result)).toEqual([0, 25, 75]);
    expect(total(result)).toBe(100);
});
