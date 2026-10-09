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

test("Global rounding adjusts getters without mutating raw tax_details", async () => {
    const store = await setupPosEnv();
    store.company.tax_calculation_rounding_method = "round_globally";

    const tax1 = store.models["account.tax"].get(1);
    const tax2 = store.models["account.tax"].get(2);
    tax1.amount = 5.0;
    tax1.price_include = true;
    tax1.include_base_amount = false;
    tax2.amount = 9.975;
    tax2.price_include = true;
    tax2.include_base_amount = false;

    const product = store.models["product.template"].get(15);
    product.list_price = 0.5;
    product.product_variant_ids[0].lst_price = 0.5;
    product.taxes_id = [tax1, tax2];

    expectFormattedPrice(product.displayPriceUnit, "$ 0.50");
    expect(product.getDisplayPrice({ withTax: true })).toBe(0.5);
    expect(product.getDisplayPrice({ withTax: false })).toBe(0.44);
    expect(product.getTaxDetails().delta_total_excluded).toBe(0.01);

    store.config.iface_tax_included = "subtotal";
    expectFormattedPrice(product.displayPriceUnit, "$ 0.44");
    store.config.iface_tax_included = "total";

    const order = store.addNewOrder();
    order.pricelist_id = false;
    order.fiscal_position_id = false;
    const line = await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);

    expect(order.displayPrice).toBe(0.5);
    expect(line.displayPrice).toBe(0.5);
    expect(line.priceWithTax).toBe(0.5);
    expect(line.priceWithoutTax).toBe(0.44);
    expect(line.priceIncl).toBe(0.5);
    expect(line.priceExcl).toBe(0.44);
    expect(line.prices.delta_total_excluded).toBe(0.01);

    line.setDiscount(10);
    expect(line.displayPrice).toBe(0.45);
    expect(line.displayPriceNoDiscount).toBe(0.5);
    expect(order.getTotalDiscount()).toBe(0.05);

    // Two separate 0.50 lines and a 0.50 + 1.00 tax-free order keep line prices at 0.50 / 1.00
    const product2 = store.models["product.template"].get(16);
    product2.list_price = 0.5;
    product2.product_variant_ids[0].lst_price = 0.5;
    product2.taxes_id = [tax1, tax2];

    const twoCandiesOrder = store.addNewOrder();
    twoCandiesOrder.pricelist_id = false;
    twoCandiesOrder.fiscal_position_id = false;
    await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, twoCandiesOrder);
    await store.addLineToOrder({ product_tmpl_id: product2, qty: 1 }, twoCandiesOrder);

    expect(twoCandiesOrder.displayPrice).toBe(1.0);
    expect(twoCandiesOrder.amountTaxes).toBe(0.13);
    expect(twoCandiesOrder.lines[0].displayPrice).toBe(0.5);
    expect(twoCandiesOrder.lines[1].displayPrice).toBe(0.5);

    product2.list_price = 1.0;
    product2.product_variant_ids[0].lst_price = 1.0;
    product2.taxes_id = [];
    const mixedOrder = store.addNewOrder();
    mixedOrder.pricelist_id = false;
    mixedOrder.fiscal_position_id = false;
    await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, mixedOrder);
    await store.addLineToOrder({ product_tmpl_id: product2, qty: 1 }, mixedOrder);

    expect(mixedOrder.displayPrice).toBe(1.5);
    expect(mixedOrder.lines[0].displayPrice).toBe(0.5);
    expect(mixedOrder.lines[1].displayPrice).toBe(1.0);
    expect(mixedOrder.lines[1].priceExcl).toBe(1.0);

    // Multi-line order where global rounding adjusts order untaxed total without altering lines
    tax1.amount = 21.0;
    product.list_price = 21.53;
    product.product_variant_ids[0].lst_price = 21.53;
    product.taxes_id = [tax1];
    product2.list_price = 21.53;
    product2.product_variant_ids[0].lst_price = 21.53;
    product2.taxes_id = [tax1];

    const multiOrder = store.addNewOrder();
    multiOrder.pricelist_id = false;
    multiOrder.fiscal_position_id = false;
    await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, multiOrder);
    await store.addLineToOrder({ product_tmpl_id: product2, qty: 1 }, multiOrder);

    expect(multiOrder.displayPrice).toBe(43.06);
    expect(multiOrder.priceExcl).toBe(35.59);
    expect(multiOrder.amountTaxes).toBe(7.47);
    expect(multiOrder.lines[0].displayPrice).toBe(21.53);
    expect(multiOrder.lines[1].displayPrice).toBe(21.53);
    expect(multiOrder.lines[0].priceExcl).toBe(17.79);
    expect(multiOrder.lines[1].priceExcl).toBe(17.79);
});

test("Global rounding keeps price-excluded line totals unshifted", async () => {
    const store = await setupPosEnv();
    store.company.tax_calculation_rounding_method = "round_globally";

    const tax15 = store.models["account.tax"].get(1);
    tax15.amount = 15.0;
    tax15.price_include = false;
    tax15.include_base_amount = false;

    const product1 = store.models["product.template"].get(15);
    const product2 = store.models["product.template"].get(16);
    product1.list_price = 6.1;
    product1.product_variant_ids[0].lst_price = 6.1;
    product1.taxes_id = [tax15];
    product2.list_price = 7.1;
    product2.product_variant_ids[0].lst_price = 7.1;
    product2.taxes_id = [tax15];

    const order = store.addNewOrder();
    order.pricelist_id = false;
    order.fiscal_position_id = false;
    await store.addLineToOrder({ product_tmpl_id: product1, qty: 1 }, order);
    await store.addLineToOrder({ product_tmpl_id: product2, qty: 1 }, order);

    expect(order.displayPrice).toBe(15.18);
    expect(order.amountTaxes).toBe(1.98);
    expect(order.lines[0].priceWithTax).toBe(7.02);
    expect(order.lines[1].priceWithTax).toBe(8.17);
});
