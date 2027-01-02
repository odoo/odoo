import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, animationFrame, queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { contains, makeMockServer, MockServer } from "@web/../tests/web_test_helpers";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...ResUiUtils };
const FEE_LINE = `.order-container .orderline:has(.product-name:contains("Service Fee"))`;

definePosModels();

describe.current.tags("desktop");

function createProduct(name, price, taxes_id = []) {
    const templateId = MockServer.env["product.template"].create({
        name,
        display_name: name,
        list_price: price,
        available_in_pos: true,
        active: true,
        type: "consu",
        uom_id: 1,
        pos_categ_ids: [1],
        taxes_id,
        attribute_line_ids: [],
        combo_ids: [],
    });
    const productId = MockServer.env["product.product"].create({
        product_tmpl_id: templateId,
        lst_price: price,
        display_name: name,
        product_tag_ids: [],
        product_template_attribute_value_ids: [],
        product_template_variant_value_ids: [],
    });
    MockServer.env["product.template"].write([templateId], { product_variant_ids: [productId] });
    return productId;
}

function createZeroTax(name) {
    return MockServer.env["account.tax"].create({
        name,
        amount: 0,
        amount_type: "percent",
        type_tax_use: "sale",
        price_include: false,
        include_base_amount: false,
        is_base_affected: true,
        company_id: 250,
        tax_group_id: 1,
        sequence: 1,
    });
}

/**
 * Mounts the PoS with the given fee presets ([name, type, amount, based_on]):
 * the first one is the default one.
 */
async function setupServiceFee(presets) {
    const feeProduct = createProduct("Service Fee", 0);
    const ids = presets.map(([name, type, amount, basedOn = "pre_discount"]) =>
        MockServer.env["pos.preset"].create({
            name,
            identification: "none",
            use_timing: false,
            attendance_ids: [],
            service_fee: true,
            service_fee_product_id: feeProduct,
            service_fee_type: type,
            service_fee_amount: amount,
            service_fee_based_on: basedOn,
        })
    );
    const store = await setupAndMountPosApp({ use_pricelist: false, set_tip_after_payment: false });
    const records = ids.map((id) => store.models["pos.preset"].get(id));
    store.config.use_presets = true;
    store.config.default_preset_id = records[0];
    store.config.available_preset_ids = records;
    return store;
}

async function expectOrder(total, fees) {
    await advanceTime(200);
    expect(queryAllTexts(`${FEE_LINE} .price`)).toEqual(fees.map((fee) => `$ ${fee}`));
    expect(Utils.getOrderTotal()).toInclude(total);
}

function expectFeeIsLastLine() {
    expect(queryAllTexts(".order-container .orderline .product-name").at(-1)).toInclude(
        "Service Fee"
    );
}

test("ServiceFeeTour: fixed, then percentage before and after discount", async () => {
    await makeMockServer();
    createProduct("Coca-Cola", 2.2);
    createProduct("Bruschetta", 8.5);
    await setupServiceFee([
        ["Fixed", "fixed", 10],
        ["Percentage before discount", "percent", 0.1],
        ["Percentage after discount", "percent", 0.1, "post_discount"],
    ]);
    const mention = () => queryAllTexts(`${FEE_LINE} .price-per-unit`).join();

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Coca-Cola");
    await expectOrder("12.20", ["10.00"]);
    // "based on" has nothing to qualify on a flat amount.
    expect(mention()).not.toInclude("discount");

    await Utils.clickControlButton("Fixed");
    await Utils.selectPreset("Percentage before discount");
    await expectOrder("2.42", ["0.22"]);
    expect(mention()).toInclude("(before discount)");

    await Utils.clickDisplayedProduct("Bruschetta");
    await expectOrder("11.77", ["1.07"]);

    // The fee is still taken from the total before discount.
    await Utils.clickNumpadButtons("%", 10);
    await expectOrder("10.92", ["1.07"]);

    await Utils.clickControlButton("Percentage before discount");
    await Utils.selectPreset("Percentage after discount");
    await expectOrder("10.84", ["0.99"]);
});

test("ServiceFeeMixedTaxQuantityTour: the quantity of a split fixed fee scales the whole fee", async () => {
    await makeMockServer();
    createProduct("Dish A", 30, [createZeroTax("Tax A")]);
    createProduct("Dish B", 10, [createZeroTax("Tax B")]);
    const store = await setupServiceFee([["Fixed 2", "fixed", 2]]);
    store.config.iface_tax_included = "total";

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Dish A");
    await Utils.clickDisplayedProduct("Dish B");
    await expectOrder("42.00", ["1.50", "0.50"]);

    await contains(`${FEE_LINE}:first`).click();
    await Utils.clickNumpadButtons(4);
    await expectOrder("48.00", ["6.00", "2.00"]);

    // The line of the second tax group drives the whole fee too.
    await contains(`${FEE_LINE}:last`).click();
    await Utils.clickNumpadButtons(2);
    await expectOrder("44.00", ["3.00", "1.00"]);
});

test("ServiceFeeCourseTour: the fee stays at the bottom of the last course", async () => {
    await makeMockServer();
    createProduct("Coca-Cola", 2.2);
    createProduct("Bruschetta", 8.5);
    createProduct("Water", 2.2);
    const store = await setupServiceFee([["Fixed 10", "fixed", 10]]);
    const expectFeeInLastCourse = () => {
        const order = store.getOrder();
        expect(order.serviceFeeLines[0].course_id).toBe(order.getLastCourse());
    };

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Coca-Cola");
    await expectOrder("12.20", ["10.00"]);
    expectFeeIsLastLine();

    await Utils.clickCourseButton();
    expectFeeInLastCourse();
    await Utils.clickDisplayedProduct("Bruschetta");
    await expectOrder("20.70", ["10.00"]);
    expectFeeIsLastLine();

    await Utils.clickCourseButton();
    expectFeeInLastCourse();
    await Utils.clickDisplayedProduct("Water");
    await expectOrder("22.90", ["10.00"]);
    expectFeeIsLastLine();
});

test("ServiceFeeTableMergeTour: a merged order carries one fee on the whole bill", async () => {
    await makeMockServer();
    createProduct("Coca-Cola", 2.2);
    createProduct("Bruschetta", 8.5);
    await setupServiceFee([["Percentage", "percent", 0.1]]);

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Coca-Cola");
    await expectOrder("2.42", ["0.22"]);

    await Utils.clickPlanButton();
    await Utils.clickTable("4");
    await Utils.clickDisplayedProduct("Bruschetta");
    await expectOrder("9.35", ["0.85"]);
    await Utils.clickPlanButton();
    await Utils.clickTable("4");

    await Utils.clickTransferButton();
    await Utils.clickTable("1");
    await expectOrder("11.77", ["1.07"]);
    expect(Utils.getOrderlineNames()).toEqual(["Coca-Cola", "Bruschetta", "Service Fee"]);
});

test("ServiceFeeRefundTour: a refunded fee is never recomputed", async () => {
    await makeMockServer();
    createProduct("Coca-Cola", 2.2);
    createProduct("Bruschetta", 8.5);
    const store = await setupServiceFee([["Percentage", "percent", 0.1]]);

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Coca-Cola");
    await Utils.clickDisplayedProduct("Bruschetta");
    await expectOrder("11.77", ["1.07"]);
    await Utils.clickPayButton();
    await Utils.clickPaymentMethod("Cash");
    await Utils.clickValidatePayment();
    await Utils.clickNextOrder();

    await Utils.clickTable("4");
    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await Utils.selectTicketFilter("Paid");
    await Utils.selectTicketOrder("001");
    await Utils.sendBufferKeys("1");
    // The cashier decides whether to give the fee back, like any other line.
    await contains(`.ticket-screen .orderline:has(.product-name:contains("Service Fee"))`).click();
    await Utils.sendBufferKeys("1");
    await Utils.clickTicketAction("Refund");
    await waitFor(".payment-screen");
    await contains(".payment-screen .back").click();
    await animationFrame();
    await expectOrder("-3.27", ["1.07"]);
    expect(store.getOrder().serviceFeeLines.map((line) => line.qty)).toEqual([-1]);

    const refund = store.getOrder();
    await Utils.clickPayButton();
    await Utils.clickPaymentMethod("Cash");
    await Utils.clickValidatePayment();
    expect(refund.state).toBe("paid");
    expect(store.router.currentScreen()).toBe("FeedbackScreen");
});
