import { describe, test, expect } from "@odoo/hoot";
import {
    createMappedTaxes,
    createOrderWithPrice,
    createTestProduct,
    getFilledOrder,
    setupMultiCurrency,
    setupPosEnv,
} from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

test("uiState", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();

    expect(order.uiState).toEqual({
        lineToRefund: {},
        displayed: true,
        booked: false,
        screen_data: {},
        selected_orderline_uuid: undefined,
        selected_paymentline_uuid: undefined,
        TipScreen: {
            inputTipAmount: "",
        },
        requiredPartnerDetails: {},
        tip: { type: false, value: false },
        last_general_customer_note: "",
        last_internal_note: "",
    });
});

test("totalItemQuantity", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const weightedProduct = store.models["product.template"].get(12);
    weightedProduct.uom_id = 15;
    await store.addLineToOrder(
        {
            product_tmpl_id: store.models["product.template"].get(7),
            payload: [
                [
                    { combo_item_id: store.models["product.combo.item"].get(1), qty: 1 },
                    { combo_item_id: store.models["product.combo.item"].get(3), qty: 1 },
                ],
            ],
            qty: 1,
        },
        order
    );
    await store.addLineToOrder(
        {
            product_tmpl_id: weightedProduct,
            qty: 2.5,
        },
        order
    );
    expect(order.totalItemQuantity).toBe(8);
});

test("setPreset", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const inPreset = store.models["pos.preset"].get(1);
    const outPreset = store.models["pos.preset"].get(2);

    expect(order.pricelist_id).toBe(inPreset.pricelist_id);
    expect(order.fiscal_position_id).toBe(inPreset.fiscal_position_id);

    order.setPreset(outPreset);

    expect(order.pricelist_id).toBe(outPreset.pricelist_id);
    expect(order.fiscal_position_id).toBe(outPreset.fiscal_position_id);

    order.setPreset(inPreset);

    expect(order.pricelist_id).toBe(inPreset.pricelist_id);
    expect(order.fiscal_position_id).toBe(inPreset.fiscal_position_id);
});

test("updateLastOrderChange", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.setGeneralCustomerNote("Customer note");
    order.setInternalNote("Internal note");
    const firstLine = order.lines[0];
    firstLine.setNote("Internal line note");
    firstLine.setCustomerNote("Customer line note");
    order.updateLastOrderChange();
    expect(order.uiState.last_general_customer_note).toBe("Customer note");
    expect(order.uiState.last_internal_note).toBe("Internal note");
    expect(firstLine.uiState.last_internal_note).toBe("Internal line note");
    expect(firstLine.uiState.last_customer_note).toBe("Customer line note");

    const originalQty = firstLine.getQuantity();
    firstLine.setQuantity(originalQty + 2);

    order.updateLastOrderChange();

    expect(order.prep_order_ids.length).toBe(2);
    const prepLines = firstLine.prep_line_ids || [];
    const totalPrepQty = prepLines.reduce((sum, l) => sum + l.quantity - l.cancelled, 0);
    expect(totalPrepQty).toBe(originalQty + 2);

    expect(order.hasChange).toBe(false);
    expect(firstLine.uiState.savedQuantity).toBe(originalQty + 2);

    firstLine.setQuantity(1);

    order.updateLastOrderChange();
    expect(order.prep_order_ids.length).toBe(2);
    const totalPrepQtyAfterCancelled = prepLines.reduce(
        (sum, l) => sum + l.quantity - l.cancelled,
        0
    );
    expect(totalPrepQtyAfterCancelled).toBe(1);
    expect(prepLines[0].cancelled).toBe(originalQty - 1);
    expect(prepLines[1].cancelled).toBe(2);

    order.updateLastOrderChange({ cancelled: true });
    expect(prepLines[0].cancelled).toBe(originalQty);
    expect(prepLines[1].cancelled).toBe(2);
});

test("getPreparationChanges", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);

    order.setGeneralCustomerNote("Customer note");
    order.setInternalNote("Internal note");
    const firstLine = order.lines[0];
    const secondLine = order.lines[1];

    const firstLineOriginalQty = firstLine.getQuantity();
    const secondLineOriginalQty = secondLine.getQuantity();

    //Check order notes and return
    const changes = order.getChanges();

    expect(changes.general_customer_note).toBe("Customer note");
    expect(changes.internal_note).toBe("Internal note");
    expect(changes.quantity).toBe(firstLineOriginalQty + secondLineOriginalQty);
    const firstOrderlineChange = changes.addedQuantity[0];
    expect(firstOrderlineChange).toEqual({
        uuid: firstLine.uuid,
        basic_name: firstLine.getProduct().name,
        product_id: firstLine.getProduct().id,
        attribute_value_names: firstLine.attribute_value_ids.map((a) => a.name),
        quantity: firstLineOriginalQty,
        note: firstLine.getNote() || "",
        customer_note: firstLine.getCustomerNote() || "",
        pos_categ_id: firstLine.getProduct().pos_categ_ids[0]?.id ?? 0,
        pos_categ_sequence: firstLine.getProduct().pos_categ_ids[0]?.sequence ?? 0,
        group: firstLine.getCourse() || false,
        combo_line_ids: firstLine?.combo_line_ids,
        combo_parent_uuid: firstLine?.combo_parent_id?.uuid,
        uom_is_base_unit: true,
    });

    //Check note update and change line quantity
    order.updateLastOrderChange();
    secondLine.setQuantity(secondLineOriginalQty + 2);
    firstLine.setNote("Internal line note");
    firstLine.setCustomerNote("Customer line note");
    const secondChanges = order.getChanges();
    const noteUpdate = secondChanges.noteUpdate[0];
    expect(noteUpdate.customer_note).toBe("Customer line note");
    expect(noteUpdate.note).toBe("Internal line note");
    const secondOrderlineChange = secondChanges.addedQuantity[0];
    expect(secondOrderlineChange).toEqual({
        uuid: secondLine.uuid,
        basic_name: secondLine.getProduct().name,
        product_id: secondLine.getProduct().id,
        attribute_value_names: secondLine.attribute_value_ids.map((a) => a.name),
        quantity: 2,
        note: secondLine.getNote() || "",
        customer_note: secondLine.getCustomerNote() || "",
        pos_categ_id: secondLine.getProduct().pos_categ_ids[0]?.id ?? 0,
        pos_categ_sequence: secondLine.getProduct().pos_categ_ids[0]?.sequence ?? 0,
        group: secondLine.getCourse() || false,
        combo_line_ids: secondLine?.combo_line_ids,
        combo_parent_uuid: secondLine?.combo_parent_id?.uuid,
        uom_is_base_unit: true,
    });

    //Check line delete
    order.updateLastOrderChange();
    const firstLineProduct = firstLine.getProduct();
    const firstLineAttributes = firstLine.attribute_value_ids.map((a) => a.name);
    const firstPrepLineUuid = firstLine.prep_line_ids[0].uuid;
    order.removeOrderline(firstLine);
    const deleteLineChanges = order.getChanges();
    const deleteOrderlineChange = deleteLineChanges.removedQuantity[0];
    expect(deleteOrderlineChange).toEqual({
        uuid: firstPrepLineUuid,
        basic_name: firstLineProduct.name,
        product_id: firstLineProduct.id,
        attribute_value_names: firstLineAttributes,
        quantity: -firstLineOriginalQty,
        group: false,
        note: "",
        customer_note: "",
        pos_categ_id: firstLineProduct.pos_categ_ids[0]?.id ?? 0,
        pos_categ_sequence: firstLineProduct.pos_categ_ids[0]?.sequence ?? 0,
        combo_line_ids: firstLine?.combo_line_ids,
        combo_parent_uuid: firstLine?.combo_parent_id?.uuid,
        uom_is_base_unit: false,
    });
});

test("removeOrderline", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.general_customer_note = "Some note";
    const line1 = order.lines[0];
    const line2 = order.lines[1];
    expect(order.getSelectedOrderline()).toBe(line2);
    order.removeOrderline(line2);
    expect(order.general_customer_note).toBe("Some note");
    expect(order.getSelectedOrderline()).toBe(line1);
    order.removeOrderline(line1);
    // General customer note should be removed when removing the last order line
    expect(order.general_customer_note).toBe("");
});

test("removeOrderline with tips enabled and no tip product loaded", async () => {
    const store = await setupPosEnv();
    store.config.iface_tipproduct = true;
    store.config.tip_product_id = false;
    const order = await getFilledOrder(store);
    const line = order.lines[0];
    order.removeOrderline(line);
    expect(order.lines).not.toInclude(line);
});

test("addPaymentline", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const cashPaymentMethod = store.models["pos.payment.method"].get(1);
    // Test that the payment line is correctly created
    const result = order.addPaymentline(cashPaymentMethod);
    const cashPaymentLine = result.data;
    expect(cashPaymentLine.payment_method_id.id).toBe(cashPaymentMethod.id);
    expect(cashPaymentLine.amount).toBe(595);
    // Update the cash payment line amount to 10 to confirm that the second created cash payment
    // line will take the remaining amount to pay (585)
    cashPaymentLine.setAmount(10);
    const result2 = order.addPaymentline(cashPaymentMethod);
    expect(result2.data.payment_method_id.id).toBe(cashPaymentMethod.id);
    expect(result2.data.amount).toBe(585);
});

test("getTotalDiscount", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const discount = order.getTotalDiscount();
    expect(discount).toBe(0);
    const taxTotals = order.prices.taxDetails;
    expect(taxTotals.base_amount).toBe(500);
    expect(taxTotals.total_amount).toBe(595);
    expect(taxTotals.tax_amount_currency).toBe(95);

    //Compute total of discount on the order
    const line1 = order.lines[0];
    const line2 = order.lines[1];
    line1.setDiscount(20);
    line2.setDiscount(50);

    expect(order.getTotalDiscount()).toBe(194);
    const taxTotalsWDiscount = order.prices.taxDetails;
    expect(taxTotalsWDiscount.base_amount).toBe(340);
    expect(taxTotalsWDiscount.total_amount).toBe(401);
    expect(taxTotalsWDiscount.tax_amount_currency).toBe(61);
});

test("preventRoundingErrorsCombo", async () => {
    const store = await setupPosEnv();
    store.models["product.product"].get(7).taxes_id = [1];
    store.models["product.product"].get(7).lst_price = 50;
    store.models["product.product"].get(8).taxes_id = [1];
    store.models["product.product"].get(9).taxes_id = [1];
    store.models["pos.preset"].get(1).pricelist_id = false;
    store.models["product.combo"].get(1).included_qty = 3;
    store.models["product.combo"].get(1).base_price = 10;
    const comboProduct1 = store.models["product.combo.item"].get(1);
    const comboProduct2 = store.models["product.combo.item"].get(2);
    comboProduct2.extra_price = 0;
    const template = store.models["product.template"].get(7);
    const order = store.addNewOrder();
    const order2 = store.addNewOrder();
    const order3 = store.addNewOrder();

    // 3 of the same product
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [[{ combo_item_id: comboProduct1, qty: 3 }]],
            qty: 1,
        },
        order
    );
    order.setOrderPrices();
    expect(order.amount_total).toBe(57.5);
    expect(order.lines[1].qty).toBe(2);
    expect(order.lines[1].price_unit).toBe(16.67);
    expect(order.lines[2].qty).toBe(1);
    expect(Math.round(order.lines[2].price_unit * 100) / 100).toBe(16.66);

    // 2 different products
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [
                    { combo_item_id: comboProduct1, qty: 1 },
                    { combo_item_id: comboProduct2, qty: 2 },
                ],
            ],
            qty: 1,
        },
        order2
    );
    order2.setOrderPrices();
    expect(order2.amount_total).toBe(57.5);
    expect(order2.lines[1].price_unit).toBe(16.67);
    expect(order2.lines[1].qty).toBe(1);
    expect(order2.lines[2].price_unit).toBe(16.67);
    expect(order2.lines[2].qty).toBe(1);
    expect(Math.round(order2.lines[3].price_unit * 100) / 100).toBe(16.66);
    expect(order2.lines[3].qty).toBe(1);

    // 3 of the same product and 3 of the same extra items
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [{ combo_item_id: comboProduct1, qty: 3 }],
                [{ combo_item_id: comboProduct1, qty: 3 }],
            ],
            qty: 1,
        },
        order3
    );
    order3.setOrderPrices();
    expect(order3.amount_total).toBe(92);
    expect(order3.lines[1].qty).toBe(2);
    expect(order3.lines[1].price_unit).toBe(16.67);
    expect(Math.round(order3.lines[2].price_unit * 100) / 100).toBe(16.66);
    expect(order3.lines[2].qty).toBe(1);
    expect(order3.lines[3].qty).toBe(3);
    expect(order3.lines[3].price_unit).toBe(10);
});

test("customer requirements", async () => {
    const store = await setupPosEnv();
    const preset = store.models["pos.preset"].get(3); // Address Required Preset
    const partner = store.models["res.partner"].get(3); // Customer Without Address
    const order = store.addNewOrder();
    order.preset_id = preset;

    // No partner
    expect(order.presetRequirementsFilled).toBe(false);
    expect(order.uiState.requiredPartnerDetails.field).toBe("Customer");
    expect(order.uiState.requiredPartnerDetails.message).toBe(
        "Please add a valid customer to the order."
    );

    // Partner
    order.partner_id = partner;
    expect(order.presetRequirementsFilled).toBe(true);
});

test("Address requirements", async () => {
    const store = await setupPosEnv();
    const preset = store.models["pos.preset"].get(4); // Address Required Preset
    const partner = store.models["res.partner"].get(3); // Customer Without Address
    const order = store.addNewOrder();
    order.preset_id = preset;
    order.partner_id = partner;

    expect(order.presetRequirementsFilled).toBe(false);
    expect(order.uiState.requiredPartnerDetails.field).toBe("Address");
    expect(order.uiState.requiredPartnerDetails.message).toBe(
        "The selected customer needs an address."
    );

    // Partner with address
    partner.street = "test abc";
    expect(order.presetRequirementsFilled).toBe(true);
});

test("slot requirement preset", async () => {
    const store = await setupPosEnv();
    const preset = store.models["pos.preset"].get(2); // Time Slot Preset
    const order = store.addNewOrder();
    order.preset_id = preset;

    // No slot
    expect(order.presetRequirementsFilled).toBe(false);
    expect(order.uiState.requiredPartnerDetails.field).toBe("Slot");
    expect(order.uiState.requiredPartnerDetails.message).toBe(
        "Please select a time slot before proceeding."
    );

    // Slot set
    order.preset_time = "2025-08-11 14:00:00";
    expect(order.presetRequirementsFilled).toBe(true);
});

test("isCustomerRequired", async () => {
    const posStore = await setupPosEnv();
    const order = await getFilledOrder(posStore);
    const existingPartner = posStore.models["res.partner"].get(3);

    expect(order.isCustomerRequired).toBe(false);
    {
        // preset - name identification
        const namePreset = posStore.models["pos.preset"].get(3);
        order.preset_id = namePreset;
        expect(order.isCustomerRequired).toBe(true);
        // with floating order name
        order.floating_order_name = "TEST-P";
        expect(order.isCustomerRequired).toBe(false);
        order.floating_order_name = "";
        // with assigned partner
        order.partner_id = existingPartner;
        expect(order.isCustomerRequired).toBe(false);
        order.partner_id = false;
    }
    {
        // preset - address identification
        const addressPreset = posStore.models["pos.preset"].get(4);
        order.preset_id = addressPreset;
        expect(order.isCustomerRequired).toBe(true);
        // with assigned partner
        order.partner_id = existingPartner;
        expect(order.isCustomerRequired).toBe(false);
        order.partner_id = false;
    }
    {
        // order invoicing
        order.preset_id = false;
        order.to_invoice = true;
        expect(order.isCustomerRequired).toBe(true);
        order.to_invoice = false;
    }
    expect(order.isCustomerRequired).toBe(false);
});

test("[get prices] check prices and taxes", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const data = order.prices;

    // Check taxes on order base_amount is 15 with 15% taxes
    const orderTaxes = data.taxDetails;
    expect(orderTaxes.base_amount).toBe(500);
    expect(orderTaxes.total_amount).toBe(595);
    expect(orderTaxes.tax_amount).toBe(95);

    // Order prices data also return the prices of all lines
    // Check first line with a price_unit of 3 and 3 qty
    const line1Data = data.baseLineByLineUuids[order.lines[0].uuid].tax_details;
    expect(line1Data.total_excluded).toBe(300);
    expect(line1Data.total_included).toBe(345);
    expect(line1Data.taxes_data[0].tax_amount).toBe(45);

    // Check second line with a price_unit of 3 and 2 qty
    const line2Data = data.baseLineByLineUuids[order.lines[1].uuid].tax_details;
    expect(line2Data.total_excluded).toBe(200);
    expect(line2Data.total_included).toBe(250);
    expect(line2Data.taxes_data[0].tax_amount).toBe(50);

    // Check with a discount on first line of 30%
    order.lines[0].setDiscount(30);
    const dataWDiscount = order.prices;
    const orderTaxesWDiscount = dataWDiscount.taxDetails;
    expect(orderTaxesWDiscount.base_amount).toBe(410);
    expect(orderTaxesWDiscount.total_amount).toBe(491.5);
    expect(orderTaxesWDiscount.tax_amount).toBe(81.5);

    // Check first line with a price_unit of 3, 3 qty and 30% discount
    const line1DataWDiscount = dataWDiscount.baseLineByLineUuids[order.lines[0].uuid].tax_details;
    expect(line1DataWDiscount.total_excluded).toBe(210);
    expect(line1DataWDiscount.total_included).toBe(241.5);
    expect(line1DataWDiscount.taxes_data[0].tax_amount).toBe(31.5);
    expect(line1DataWDiscount.discount_amount).toBe(103.5);

    // No discount values should still represent the line without discount
    expect(line1DataWDiscount.no_discount_total_excluded).toBe(300);
    expect(line1DataWDiscount.no_discount_total_included).toBe(345);
    expect(line1DataWDiscount.no_discount_taxes_data[0].tax_amount).toBe(45);
});

test("showChange remains true when change line name is translated", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const cashPaymentMethod = store.models["pos.payment.method"].get(1);

    const { data: paymentLine } = order.addPaymentline(cashPaymentMethod);
    const overpaidAmount = order.totalDue + 5;
    paymentLine.setAmount(overpaidAmount);

    const changeAmount = paymentLine.getAmount() - order.totalDue;
    const changeLine = order.models["pos.payment"].create({
        pos_order_id: order,
        payment_method_id: cashPaymentMethod,
    });
    changeLine.setAmount(-changeAmount);
    changeLine.name = "Retour"; // Simulate translated "return"
    changeLine.is_change = true;

    order.state = "paid";

    expect(order.change).toBe(-changeAmount);
    expect(order.showChange).toBe(true);
});

test("priceDoesntChangeWhenChangingPreset", async () => {
    const store = await setupPosEnv();
    store.models["pos.preset"].get(1).pricelist_id = false;
    const otherPreset = store.models["pos.preset"].get(2);
    store.models["product.combo"].get(1).included_qty = 2;
    const comboProduct1 = store.models["product.combo.item"].get(1);
    const comboProductExtra = store.models["product.combo.item"].get(2);
    const comboProduct2 = store.models["product.combo.item"].get(3);
    const template = store.models["product.template"].get(7);
    const order = store.addNewOrder();
    const order2 = store.addNewOrder();
    const order3 = store.addNewOrder();
    const order4 = store.addNewOrder();

    // Normal flow with extras
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [{ combo_item_id: comboProduct1, qty: 2 }],
                [{ combo_item_id: comboProduct2, qty: 2 }],
            ],
            qty: 1,
        },
        order
    );
    order.setOrderPrices();
    let total = order.amount_total;
    order.setPreset(otherPreset);
    order.setOrderPrices();
    expect(order.amount_total).toBe(total);

    // Normal flow
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [[{ combo_item_id: comboProduct1, qty: 2 }]],
            qty: 1,
        },
        order2
    );
    order2.setOrderPrices();
    total = order2.amount_total;
    order2.setPreset(otherPreset);
    order2.setOrderPrices();
    expect(order2.amount_total).toBe(total);

    // Flow with products with extra price
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [{ combo_item_id: comboProduct1, qty: 2 }],
                [{ combo_item_id: comboProductExtra, qty: 2 }],
            ],
            qty: 1,
        },
        order3
    );
    order3.setOrderPrices();
    total = order3.amount_total;
    order3.setPreset(otherPreset);
    order3.setOrderPrices();
    expect(order3.amount_total).toBe(total);

    // Flow with all the same product
    await store.addLineToOrder(
        {
            product_tmpl_id: template,
            payload: [
                [{ combo_item_id: comboProduct1, qty: 2 }],
                [{ combo_item_id: comboProduct1, qty: 2 }],
            ],
            qty: 1,
        },
        order4
    );
    order4.setOrderPrices();
    total = order4.amount_total;
    order4.setPreset(otherPreset);
    order4.setOrderPrices();
    expect(order4.amount_total).toBe(total);
});

test("finalized", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();

    order.state = "draft";
    expect(order.finalized).toBe(false);

    order.state = "paid";
    expect(order.finalized).toBe(true);

    order.state = "done";
    expect(order.finalized).toBe(true);

    order.state = "cancel";
    expect(order.finalized).toBe(true);
});

test("comboLineSplitFollowsChoicesSequence", async () => {
    const store = await setupPosEnv();
    store.models["pos.preset"].get(1).pricelist_id = false;
    store.models["product.product"].get(7).lst_price = 100;
    const chairsCombo = store.models["product.combo"].get(1);
    const desksCombo = store.models["product.combo"].get(2);
    chairsCombo.included_qty = 2;
    chairsCombo.qty_max = 2;
    const template = store.models["product.template"].get(7);
    // The chairs choice is displayed last but comes first in the configurator payload (by id)
    template.combo_ids = [desksCombo.id, chairsCombo.id];
    const chair = store.models["product.combo.item"].get(1);
    const desk = store.models["product.combo.item"].get(3);

    const checkComboLines = async (basePrice, expectedLines) => {
        chairsCombo.base_price = basePrice;
        desksCombo.base_price = basePrice;
        const order = store.addNewOrder();
        await store.addLineToOrder(
            {
                product_tmpl_id: template,
                payload: [
                    [
                        { combo_item_id: chair, qty: 2 },
                        { combo_item_id: desk, qty: 1 },
                    ],
                ],
                qty: 1,
            },
            order
        );
        const getComboLines = () =>
            order.lines[0].combo_line_ids.map((line) => [
                line.combo_item_id.id,
                line.qty,
                Math.round(line.price_unit * 100) / 100,
            ]);
        expect(getComboLines()).toEqual(expectedLines);
        // The prices are recomputed when the pricelist is set
        order.setPricelist(order.pricelist_id);
        expect(getComboLines()).toEqual(expectedLines);
    };

    // The last chair absorbs the rounding difference
    await checkComboLines(10, [
        [desk.id, 1, 33.33],
        [chair.id, 1, 33.33],
        [chair.id, 1, 33.34],
    ]);
    // Choices with a free product have a 0 base price: the last chair gets the combo price
    await checkComboLines(0, [
        [desk.id, 1, 0],
        [chair.id, 1, 0],
        [chair.id, 1, 100],
    ]);
});

test("Ignore attribute always extra price with combo", async () => {
    const store = await setupPosEnv();
    store.models["pos.preset"].get(1).pricelist_id = false;
    const combo = store.models["product.combo"].get(1);
    const comboItem = store.models["product.combo.item"].get(1);
    comboItem.product_id = store.models["product.product"].get(52);
    const comboTemplate = store.models["product.template"].get(7);
    const comboProduct = store.models["product.product"].get(7);
    comboTemplate.combo_ids = [combo.id];

    const order = store.addNewOrder();
    await store.addLineToOrder(
        {
            product_tmpl_id: comboTemplate,
            payload: [
                [
                    {
                        combo_item_id: comboItem,
                        configuration: {
                            attribute_value_ids: [6],
                        },
                        qty: 1,
                    },
                ],
            ],
            qty: 1,
        },
        order
    );
    order.setOrderPrices();
    expect(order.amount_total).toBe(comboProduct.lst_price);
});

describe("multi-currency payments", () => {
    // 1 Ⓐ = 15 $ and 1 $ = 15 Ⓑ, see setupMultiCurrency
    const setup = async (price) => {
        const store = await setupPosEnv();
        const currencies = setupMultiCurrency(store);
        const order = await createOrderWithPrice(store, price);
        const card = store.models["pos.payment.method"].get(2);
        return { store, order, card, ...currencies };
    };

    describe("getRemainingDueCurrency", () => {
        test("without payment, the total converted in the currency", async () => {
            const { order, usd, xtb, xta } = await setup(136.57);

            expect(order.getRemainingDueCurrency(usd)).toBe(136.57);
            expect(order.getRemainingDueCurrency(xtb)).toBe(2048.55);
            expect(order.getRemainingDueCurrency(xta)).toBe(9.1);
        });

        test("lines in the same currency count for their own amount", async () => {
            const { order, card, usd, xtb } = await setup(9.11);
            const line = order.addPaymentline(card, { currency: xtb }).data;
            line.setAmount(100, xtb);

            expect(line.amount).toBe(6.67);
            // Not 2.44 $ converted back (36.60 Ⓑ)
            expect(order.getRemainingDueCurrency(xtb)).toBe(36.65);
            expect(order.getRemainingDueCurrency(usd)).toBe(2.44);
        });

        test("lines in another currency are converted", async () => {
            const { order, card, xtb, xta } = await setup(136.57);
            order.addPaymentline(card).data.setAmount(100);

            // 36.57 $ left converted once (2.438 Ⓐ), not 9.10 Ⓐ - 6.67 Ⓐ (100 $) = 2.43 Ⓐ
            expect(order.getRemainingDueCurrency(xta)).toBe(2.44);
            expect(order.getRemainingDueCurrency(xtb)).toBe(548.55);
        });

        test("ignores lines not done and change lines", async () => {
            const { order, card, xta } = await setup(136.57);
            const line = order.addPaymentline(card, { currency: xta }).data;
            line.setAmount(5, xta);

            line.payment_status = "pending";
            expect(order.getRemainingDueCurrency(xta)).toBe(9.1);

            line.payment_status = "done";
            expect(order.getRemainingDueCurrency(xta)).toBe(4.1);

            line.is_change = true;
            expect(order.getRemainingDueCurrency(xta)).toBe(9.1);
        });

        test("negative when the order is overpaid", async () => {
            const { order, card, xta } = await setup(136.57);
            order.addPaymentline(card, { currency: xta }).data.setAmount(10, xta);

            expect(order.getRemainingDueCurrency(xta)).toBe(-0.9);
        });
    });

    test("getDefaultAmountDueToPayIn", async () => {
        const { order, card, usd, xtb } = await setup(9.11);
        order.addPaymentline(card, { currency: xtb }).data.setAmount(100, xtb);

        expect(order.getDefaultAmountDueToPayIn(card)).toBe(2.44);
        expect(order.getDefaultAmountDueToPayIn(card, usd)).toBe(2.44);
        expect(order.getDefaultAmountDueToPayIn(card, xtb)).toBe(36.65);
    });

    describe("addPaymentline in a foreign currency", () => {
        for (const [price, amountCurrency] of [
            [136.57, 9.1], // 9.104666... Ⓐ = 136.50 $
            [136.6, 9.11], // 9.106666... Ⓐ = 136.65 $
            [136.65, 9.11],
        ]) {
            test(`pays exactly a $${price} order`, async () => {
                const { order, card, xta } = await setup(price);
                const line = order.addPaymentline(card, { currency: xta }).data;

                expect(line.foreign_currency_id.id).toBe(xta.id);
                expect(line.amount_currency).toBe(amountCurrency);
                expect(line.amount).toBe(price);
                expect(order.amountPaid).toBe(price);
                expect(order.remainingDue).toBe(0);
                expect(order.change).toBe(0);
                expect(order.getRemainingDueCurrency(xta)).toBe(0);
            });
        }

        test("pays the rest after a partial payment in the same currency", async () => {
            const { order, card, xtb } = await setup(9.11);
            order.addPaymentline(card, { currency: xtb }).data.setAmount(100, xtb);
            const line = order.addPaymentline(card, { currency: xtb }).data;

            expect(line.amount_currency).toBe(36.65);
            expect(line.amount).toBe(2.44);
            expect(order.amountPaid).toBe(9.11);
            expect(order.remainingDue).toBe(0);
            expect(order.change).toBe(0);
        });

        test("pays the rest after two lines in the same currency", async () => {
            const { order, card, xta } = await setup(136.57);
            const line1 = order.addPaymentline(card, { currency: xta }).data;
            line1.setAmount(5, xta);

            expect(line1.amount).toBe(75);

            const line2 = order.addPaymentline(card, { currency: xta }).data;

            expect(line2.amount_currency).toBe(4.1);
            // 4.10 Ⓐ = 61.50 $, booked as the 61.57 $ left to pay
            expect(line2.amount).toBe(61.57);
            expect(order.amountPaid).toBe(136.57);
            expect(order.remainingDue).toBe(0);
            expect(order.change).toBe(0);
        });

        test("pays the rest after a payment in the POS currency", async () => {
            const { order, card, xta } = await setup(136.57);
            order.addPaymentline(card).data.setAmount(100);
            const line = order.addPaymentline(card, { currency: xta }).data;

            expect(line.amount_currency).toBe(2.44);
            // 2.44 Ⓐ = 36.60 $, booked as the 36.57 $ left to pay
            expect(line.amount).toBe(36.57);
            expect(order.amountPaid).toBe(136.57);
            expect(order.remainingDue).toBe(0);
            expect(order.change).toBe(0);
        });

        test("no company currency amount on a line of 0 in the foreign currency", async () => {
            const { order, card, xta } = await setup(136.57);
            order.addPaymentline(card).data.setAmount(136.5);
            // 0.07 $ left = 0.0047 Ⓐ, rounded to 0.00 Ⓐ
            const line = order.addPaymentline(card, { currency: xta }).data;

            expect(line.amount_currency).toBe(0);
            // Displayed as `amount_currency || amount` in Ⓐ (payment_lines.js,
            // generate_printer_data.js): a non-zero amount would show 0.07 $ as 0.07 Ⓐ
            expect(line.amount).toBe(0);
        });

        test("pays a refund exactly", async () => {
            const { order, card, xta } = await setup(136.57);
            order.lines[0].setQuantity(-1);
            const line = order.addPaymentline(card, { currency: xta }).data;

            expect(order.totalDue).toBe(-136.57);
            expect(line.amount_currency).toBe(-9.1);
            expect(line.amount).toBe(-136.57);
            expect(order.remainingDue).toBe(0);
            expect(order.change).toBe(0);
        });
    });

    describe("remainingDueAmount", () => {
        test("in the POS currency", async () => {
            const { order, card } = await setup(136.57);
            const line = order.addPaymentline(card).data;
            line.setAmount(100);

            expect(order.remainingDueAmount).toBe(36.57);

            line.setAmount(150);
            expect(order.remainingDueAmount).toBe(-13.43);
        });

        test("remaining in the currency of the first payment line", async () => {
            const { order, card, xtb } = await setup(9.11);
            order.addPaymentline(card, { currency: xtb }).data.setAmount(100, xtb);

            expect(order.hasRemainingDue).toBe(true);
            expect(order.remainingDueAmount).toBe(36.65);
        });

        test("change in the currency of the first payment line", async () => {
            const { order, card, xta } = await setup(136.57);
            const line = order.addPaymentline(card, { currency: xta }).data;
            line.setAmount(10, xta);

            expect(line.amount).toBe(150);
            expect(order.change).toBe(-13.43);
            expect(order.hasRemainingDue).toBe(false);
            expect(order.remainingDueAmount).toBe(-0.9);
        });

        test("zero when paid in full in a foreign currency", async () => {
            const { order, card, xta } = await setup(136.57);
            order.addPaymentline(card, { currency: xta });

            expect(order.hasRemainingDue).toBe(false);
            expect(order.remainingDueAmount).toBe(0);
        });
    });
});

describe("fiscal position", () => {
    const taxIds = (line) => line.tax_ids.map((tax) => tax.id);

    test("setFiscalPosition remaps the lines from the product taxes", async () => {
        const store = await setupPosEnv();
        const { fp1, fp2, tax, taxFp1, taxFp2 } = createMappedTaxes(store);
        const { template } = createTestProduct(store, { taxes_id: [tax] });
        const order = store.addNewOrder();
        order.setFiscalPosition(false);
        const line = await store.addLineToOrder({ product_tmpl_id: template }, order);
        expect(taxIds(line)).toEqual([tax.id]);

        order.setFiscalPosition(fp1);
        expect(taxIds(line)).toEqual([taxFp1.id]);
        order.setFiscalPosition(false);
        expect(taxIds(line)).toEqual([tax.id]);
        order.setFiscalPosition(fp2);
        expect(taxIds(line)).toEqual([taxFp2.id]);
    });

    test("line taxes are not remapped when the fiscal position mapping changes", async () => {
        const store = await setupPosEnv();
        const { fp1, tax, taxFp1, taxFp2 } = createMappedTaxes(store);
        const { template } = createTestProduct(store, { taxes_id: [tax] });
        const order = store.addNewOrder();
        order.setFiscalPosition(fp1);
        const line = await store.addLineToOrder(
            { product_tmpl_id: template, price_unit: 100 },
            order
        );
        expect(taxIds(line)).toEqual([taxFp1.id]);
        expect(order.priceIncl).toBe(110);

        fp1.tax_map = { [tax.id]: [taxFp2.id] };
        expect(taxIds(line)).toEqual([taxFp1.id]);
        expect(order.priceIncl).toBe(110);
    });

    test("setFiscalPosition keeps the taxes of a refund line", async () => {
        const store = await setupPosEnv();
        const { fp1, fp2, tax, taxFp1 } = createMappedTaxes(store);
        const { template } = createTestProduct(store, { taxes_id: [tax] });
        const refundedOrder = store.addNewOrder();
        refundedOrder.setFiscalPosition(fp1);
        const refundedLine = await store.addLineToOrder(
            { product_tmpl_id: template },
            refundedOrder
        );
        const order = store.addNewOrder();
        order.setFiscalPosition(fp1);
        const line = await store.addLineToOrder({ product_tmpl_id: template }, order);
        line.update({ refunded_orderline_id: refundedLine });

        order.setFiscalPosition(fp2);
        expect(taxIds(line)).toEqual([taxFp1.id]);
    });

    test("setFiscalPosition leaves service fee lines to their recompute", async () => {
        const store = await setupPosEnv();
        const { fp1, tax, taxFp1 } = createMappedTaxes(store);
        const { template } = createTestProduct(store, { taxes_id: [tax] });
        const { variant: feeProduct } = createTestProduct(store, {
            name: "Service Fee",
            price: 0,
            taxes_id: [tax],
        });
        const preset = store.models["pos.preset"].create({
            name: "Service fee preset",
            identification: "none",
            use_timing: false,
            attendance_ids: [],
            service_fee: true,
            service_fee_product_id: feeProduct,
            service_fee_type: "percent",
            service_fee_amount: 0.1,
            service_fee_based_on: "pre_discount",
        });
        const order = store.addNewOrder({ preset_id: preset, fiscal_position_id: false });
        await store.addLineToOrder({ product_tmpl_id: template, price_unit: 100 }, order);
        order.recomputeServiceFees();
        expect(order.serviceFeeLines.map(taxIds)).toEqual([[tax.id]]);

        // The fee is built from the taxes of the other lines, not from its product
        order.setFiscalPosition(fp1);
        expect(order.serviceFeeLines.map(taxIds)).toEqual([[tax.id]]);
        order.recomputeServiceFees();
        expect(order.serviceFeeLines.map(taxIds)).toEqual([[taxFp1.id]]);
    });
});
