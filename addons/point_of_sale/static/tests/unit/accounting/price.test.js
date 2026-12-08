import { test, expect } from "@odoo/hoot";
import { expectFormattedPrice, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { getFilledOrderForPriceCheck } from "./utils";

definePosModels();

test("Prices includes", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrderForPriceCheck(store);
    const details = order.prices.taxDetails;
    const line1 = order.lines[0].prices;
    const line2 = order.lines[1].prices;

    // Order prices
    expect(details.base_amount).toBe(1100);
    expect(details.tax_amount).toBe(290);
    expect(details.total_amount).toBe(1390);

    // First line (25% on 1000)
    expect(line1.total_included).toBe(1250);
    expect(line1.total_excluded).toBe(1000);
    expect(line1.taxes_data[0].tax_amount).toBe(250);
    expect(line1.taxes_data[0].tax.amount).toBe(25);

    // Second line (15% + 25% on 100)
    expect(line2.total_included).toBe(140);
    expect(line2.total_excluded).toBe(100);
    expect(line2.taxes_data[0].tax_amount).toBe(15);
    expect(line2.taxes_data[0].tax.amount).toBe(15);
    expect(line2.taxes_data[1].tax_amount).toBe(25);
    expect(line2.taxes_data[1].tax.amount).toBe(25);

    // Formatted prices
    expectFormattedPrice(order.currencyDisplayPrice, "$ 1,390.00");
    expectFormattedPrice(order.currencyAmountTaxes, "$ 290.00");
    expectFormattedPrice(order.lines[0].currencyDisplayPrice, "$ 1,250.00");
    expectFormattedPrice(order.lines[0].currencyDisplayPriceUnit, "$ 1,250.00");
    expectFormattedPrice(order.lines[0].currencyDisplayPriceUnitExcl, "$ 1,000.00");
    expectFormattedPrice(order.lines[1].currencyDisplayPrice, "$ 140.00");
    expectFormattedPrice(order.lines[1].currencyDisplayPriceUnit, "$ 140.00");
    expectFormattedPrice(order.lines[1].currencyDisplayPriceUnitExcl, "$ 100.00");
});

test("Prices excludes", async () => {
    const store = await setupPosEnv();
    store.config.iface_tax_included = "subtotal";
    const order = await getFilledOrderForPriceCheck(store);

    // Formatted prices
    expectFormattedPrice(order.currencyDisplayPrice, "$ 1,100.00");
    expectFormattedPrice(order.lines[0].currencyDisplayPrice, "$ 1,000.00");
    expectFormattedPrice(order.lines[0].currencyDisplayPriceUnit, "$ 1,000.00");
    expectFormattedPrice(order.lines[1].currencyDisplayPrice, "$ 100.00");
    expectFormattedPrice(order.lines[1].currencyDisplayPriceUnit, "$ 100.00");
});

test("Combo prices incl and excl", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();

    const template = store.models["product.template"].get(7);
    const comboProduct = store.models["product.combo.item"].get(1);

    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [[{ combo_item_id: comboProduct, qty: 1 }]],
            qty: 1,
        },
        order
    );
    order.setOrderPrices();

    const [comboParentLine, comboChildLine] = order.lines;

    expect(comboParentLine.comboTotalPrice).toBe(3.75);
    expect(comboParentLine.comboTotalPriceWithoutTax).toBe(3);

    expect(comboChildLine.comboTotalPrice).toBe(3.75);
    expect(comboChildLine.comboTotalPriceWithoutTax).toBe(3);
});

test("Tax-included prices keep their own amount under global rounding", async () => {
    // 0.50 incl. 5% + 9.975% = 0.43 + 0.02 + 0.04 = 0.49, the missing cent being a rounding delta.
    const store = await setupPosEnv();
    store.company.tax_calculation_rounding_method = "round_globally";
    const taxGst = store.models["account.tax"].get(2);
    const taxQst = store.models["account.tax"].get(4);
    Object.assign(taxGst, { amount: 5, price_include: true });
    Object.assign(taxQst, { amount: 9.975, include_base_amount: false });
    const candy = store.models["product.template"].get(16);
    const taxFree = store.models["product.template"].get(15);
    const taxedExcl = store.models["product.template"].get(5); // 15% price-excluded
    for (const [product, price] of [
        [candy, 0.5],
        [taxFree, 2],
        [taxedExcl, 1],
    ]) {
        product.list_price = price;
        product.product_variant_ids[0].lst_price = price;
    }
    candy.taxes_id = [taxGst, taxQst];
    taxFree.taxes_id = [];
    expectFormattedPrice(candy.displayPriceUnit, "$ 0.50");
    expect(candy.getTaxDetails().total_included).toBe(0.5);
    expect(candy.getTaxDetails().total_excluded).toBe(0.44);

    const combo = store.models["product.template"].get(7);
    combo.list_price = 1;
    combo.product_variant_ids[0].lst_price = 1;
    for (const id of [1, 2]) {
        const group = store.models["product.combo"].get(id);
        Object.assign(group, { base_price: 0.5, qty_free: 1 });
        group.combo_item_ids[0].product_id.taxes_id = [taxGst, taxQst];
    }
    expect(combo.getComboTaxDetails().total_included).toBe(1);
    expect(combo.getComboTaxDetails().total_excluded).toBe(0.88);

    const order = store.addNewOrder();
    order.pricelist_id = false;
    for (const product of [candy, candy, taxFree]) {
        await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order, { merge: false });
    }
    expect(order.lines.map((line) => line.displayPrice)).toEqual([0.5, 0.5, 2]);
    expect(order.displayPrice).toBe(3);
    order.setOrderPrices();
    expect(order.amount_total).toBe(3);
    expect(order.amount_tax).toBe(0.13);
    expect(order.lines.map((line) => line.price_subtotal_incl)).toEqual([0.5, 0.5, 2]);
    expect(order.lines.map((line) => line.price_subtotal)).toEqual([0.44, 0.44, 2]);

    order.lines[1].setDiscount(10);
    expect(order.lines[1].displayPrice).toBe(0.45);
    expect(order.getTotalDiscount()).toBe(0.05);

    store.config.iface_tax_included = "subtotal";
    expect(order.lines.map((line) => line.displayPrice)).toEqual([0.44, 0.39, 2]);

    // With a price-excluded tax, the order is rounded on its untaxed amount (0.43 + 1.00):
    // the lines stay consistent with the total.
    store.config.iface_tax_included = "total";
    const mixedOrder = store.addNewOrder();
    mixedOrder.pricelist_id = false;
    for (const product of [candy, taxedExcl]) {
        await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, mixedOrder);
    }
    expect(mixedOrder.lines.map((line) => line.displayPrice)).toEqual([0.49, 1.15]);
    expect(mixedOrder.displayPrice).toBe(1.64);

    // Refunding the excluded-tax item puts it in its own rounding group: Candy stays 0.50.
    mixedOrder.lines[1].setQuantity(-1);
    expect(mixedOrder.lines.map((line) => line.displayPrice)).toEqual([0.5, -1.15]);
    expect(mixedOrder.displayPrice).toBe(-0.65);

    // Refunding a tax-included item on its own keeps its full -0.50 amount.
    const refundOrder = store.addNewOrder();
    refundOrder.pricelist_id = false;
    await store.addLineToOrder({ product_tmpl_id: candy, qty: -1 }, refundOrder);
    expect(refundOrder.lines[0].displayPrice).toBe(-0.5);
    expect(refundOrder.displayPrice).toBe(-0.5);

    // Re-rounding avoids 21.54 from shared deltas on 21% lines, and amountTaxes is rounded (7.47).
    Object.assign(taxGst, { amount: 21, price_include: true });
    for (const product of [candy, taxFree]) {
        product.list_price = 21.53;
        product.product_variant_ids[0].lst_price = 21.53;
        product.taxes_id = [taxGst];
    }
    const inclOrder = store.addNewOrder();
    inclOrder.pricelist_id = false;
    for (const product of [candy, taxFree]) {
        await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, inclOrder);
    }
    expect(inclOrder.displayPrice).toBe(43.06);
    expect(inclOrder.priceExcl).toBe(35.59);
    expect(inclOrder.amountTaxes).toBe(7.47);
    expect(inclOrder.lines.map((line) => line.displayPrice)).toEqual([21.53, 21.53]);
});
