import { describe, expect, test, beforeEach } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";
import { deactivateAllProgramsExcept } from "@pos_loyalty/../tests/unit/utils";

import { ProductTemplate } from "@point_of_sale/../tests/unit/data/product_template.data";
import { ProductProduct } from "@point_of_sale/../tests/unit/data/product_product.data";
import { AccountTaxGroup } from "@point_of_sale/../tests/unit/data/account_tax_group.data";
import { AccountTax } from "@point_of_sale/../tests/unit/data/account_tax.data";
import { PosConfig } from "@point_of_sale/../tests/unit/data/pos_config.data";
import { ResPartner } from "@point_of_sale/../tests/unit/data/res_partner.data";
import { LoyaltyProgram } from "@pos_loyalty/../tests/unit/data/loyalty_program.data";
import { LoyaltyRule } from "@pos_loyalty/../tests/unit/data/loyalty_rule.data";
import { LoyaltyCard } from "@pos_loyalty/../tests/unit/data/loyalty_card.data";
import { LoyaltyReward } from "@pos_loyalty/../tests/unit/data/loyalty_reward.data";

const Utils = { ...PosUiUtils, ...ResUiUtils };
const productA20 = "Product A (20%)";
const productB25 = "Product B (25%)";
const bottle = "Bottle";
const LOYALTY_ID = 9101;
const PROMOTION_ID = 9102;
const NEXT_ORDER_ID = 9103;
const POINTS_REWARD_ID = 9104;
const PARTNER_ID = 9101;
const INITIAL_POINTS = 100;
const WRITE_DATE = "2025-01-01 10:00:00";

AccountTaxGroup._records.push(
    { id: 9101, name: "TAX 20%", pos_receipt_label: "Tax" },
    { id: 9102, name: "TAX 25%", pos_receipt_label: "Tax" }
);
for (const [id, amount] of [
    [9101, 20],
    [9102, 25],
]) {
    AccountTax._records.push({
        id,
        name: `${amount}%`,
        amount,
        amount_type: "percent",
        price_include: false,
        tax_group_id: id,
    });
}

function addProduct(id, name, price, taxes, type = "consu") {
    const vals = { id, name, display_name: name, type, taxes_id: taxes, available_in_pos: true };
    ProductTemplate._records.push({ ...vals, list_price: price, product_variant_ids: [] });
    ProductProduct._records.push({ ...vals, product_tmpl_id: id, lst_price: price });
}

addProduct(9101, productA20, 10, [9101]);
addProduct(9102, productB25, 20, [9102]);
addProduct(9103, "Split Payment Product", 0, [], "service");
addProduct(9104, bottle, 100, []);
addProduct(9105, "10% on your order", 0, [], "service");

PosConfig._records = PosConfig._records.map((record) => ({
    ...record,
    split_payment_product_id: 9103,
}));

ResPartner._records.push({
    id: PARTNER_ID,
    name: "Alice",
    lang: "en_US",
    address: "",
    invoice_emails: "",
    write_date: WRITE_DATE,
});

function addProgram(id, program_type, applies_on, rule, reward) {
    LoyaltyProgram._records.push({
        id,
        name: program_type,
        trigger: "auto",
        applies_on,
        program_type,
        is_payment_program: false,
        pricelist_ids: [],
        limit_usage: false,
        is_nominative: program_type === "loyalty",
        portal_point_name: "Points",
        trigger_product_ids: [],
        rule_ids: [id],
        reward_ids: [reward.id ?? id],
        write_date: WRITE_DATE,
    });
    LoyaltyRule._records.push({
        id,
        program_id: id,
        valid_product_ids: [],
        any_product: true,
        currency_id: 1,
        reward_point_amount: 1,
        reward_point_split: false,
        reward_point_mode: "order",
        minimum_qty: 0,
        minimum_amount: 0,
        minimum_amount_tax_mode: "incl",
        mode: "auto",
        code: false,
        write_date: WRITE_DATE,
        ...rule,
    });
    LoyaltyReward._records.push({
        id,
        description: "10% on your order",
        program_id: id,
        reward_type: "discount",
        required_points: 1,
        clear_wallet: false,
        currency_id: 1,
        discount: 10,
        discount_mode: "percent",
        discount_applicability: "order",
        all_discount_product_ids: [],
        is_global_discount: true,
        discount_max_amount: 0,
        discount_line_product_id: 9105,
        reward_product_ids: [],
        reward_product_qty: 1,
        reward_product_domain: "[]",
        write_date: WRITE_DATE,
        ...reward,
    });
}

addProgram(
    LOYALTY_ID,
    "loyalty",
    "both",
    { reward_point_mode: "money" },
    {
        id: POINTS_REWARD_ID,
        required_points: 50,
    }
);
addProgram(PROMOTION_ID, "promotion", "current", { minimum_qty: 1, minimum_amount: 50 }, {});
addProgram(
    NEXT_ORDER_ID,
    "next_order_coupons",
    "future",
    { minimum_qty: 1, minimum_amount: 15 },
    {}
);
LoyaltyCard._records.push({
    id: 9101,
    code: "CARD-ALICE",
    points: INITIAL_POINTS,
    partner_id: PARTNER_ID,
    program_id: LOYALTY_ID,
    write_date: WRITE_DATE,
});

definePosModels();

const rewardLines = (order) => order.lines.filter((line) => line.is_reward_line);
const round2 = (n) => Math.round(n * 100) / 100;

async function splitAndPayShare(store, originOrder, amount) {
    await Utils.splitAndPay("Card", amount);
    const splitOrder = store.models["pos.order"]
        .filter((order) => order.split_origin_order_uuid === originOrder.uuid)
        .at(-1);
    expect(splitOrder.state).toBe("paid");
    expect(rewardLines(splitOrder)).toHaveLength(0);
    await Utils.clickNextOrder();
    return splitOrder;
}

describe("SplitPayment - Loyalty", () => {
    let store;
    let partner;

    beforeEach(async () => {
        store = await setupAndMountPosApp({ set_tip_after_payment: false });
        deactivateAllProgramsExcept(store, [LOYALTY_ID, PROMOTION_ID, NEXT_ORDER_ID]);
        partner = store.models["res.partner"].get(PARTNER_ID);
        await store.loadPartnerCards([PARTNER_ID]);
    });

    test("Points: only the customer of the origin order earns, on the whole table", async () => {
        await Utils.clickTable("1");
        await Utils.clickDisplayedProduct(productA20);
        await Utils.clickDisplayedProduct(productB25);
        const originOrder = store.getOrder();
        originOrder.setPartner(partner);
        await animationFrame();
        await Utils.clickPayButton();
        const splitOrders = [
            await splitAndPayShare(store, originOrder, "10"),
            await splitAndPayShare(store, originOrder, "12"),
        ];

        const loyalty = store.models["loyalty.program"].get(LOYALTY_ID);
        for (const [mode, points] of [
            ["money", 37],
            ["order", 1],
            ["unit", 2],
        ]) {
            loyalty.rule_ids[0].reward_point_mode = mode;
            expect(splitOrders.map((order) => loyalty.getEarnedPoints(order))).toEqual([0, 0]);
            expect(loyalty.getEarnedPoints(originOrder)).toBe(points);
            expect(loyalty.getNewBalance(originOrder)).toBe(INITIAL_POINTS + points);
        }
        const nextOrder = store.models["loyalty.program"].get(NEXT_ORDER_ID);
        expect(splitOrders.map((order) => nextOrder.getEarnedPoints(order))).toEqual([0, 0]);
        expect(nextOrder.getEarnedPoints(originOrder)).toBe(1);

        await Utils.clickPaymentMethod("Card");
        await Utils.clickValidatePayment();
        expect(originOrder.state).toBe("paid");
    });

    test("Refund: the points are reversed on the whole table, not on the remaining amount", async () => {
        await Utils.clickTable("1");
        await Utils.clickDisplayedProduct(productA20);
        await Utils.clickDisplayedProduct(productB25);
        const originOrder = store.getOrder();
        originOrder.setPartner(partner);
        await animationFrame();
        await Utils.clickPayButton();
        const splitOrder = await splitAndPayShare(store, originOrder, "30");
        await Utils.clickPaymentMethod("Card");
        await Utils.clickValidatePayment();
        expect(round2(originOrder.priceIncl)).toBe(7);

        const loyalty = store.models["loyalty.program"].get(LOYALTY_ID);
        const getReversedPoints = (lines) => {
            const refund = store.createNewOrder({ is_refund: true });
            for (const line of lines) {
                store.models["pos.order.line"].create({
                    order_id: refund,
                    product_id: line.product_id,
                    price_unit: line.price_unit,
                    tax_ids: line.tax_ids,
                    qty: -line.getQuantity(),
                    refunded_orderline_id: line,
                });
            }
            return round2(loyalty.getEarnedPoints(refund));
        };
        const dishes = originOrder.nonSplitPaymentLines;
        expect(getReversedPoints(dishes)).toBe(-37);
        expect(getReversedPoints(originOrder.lines)).toBe(-37);
        expect(getReversedPoints([dishes[0]])).toBe(-12);
        expect(getReversedPoints(splitOrder.lines)).toBe(0);
    });

    test("Promotion: the split lines never break the minimums of the origin order", async () => {
        deactivateAllProgramsExcept(store, [PROMOTION_ID]);
        await Utils.clickTable("1");
        await Utils.clickDisplayedProduct(bottle);
        const originOrder = store.getOrder();
        expect(originOrder.priceIncl).toBe(90);
        await Utils.clickPayButton();

        const splitOrder = await splitAndPayShare(store, originOrder, "60");
        expect(splitOrder.priceIncl).toBe(60);
        originOrder.recomputeRewards();
        expect(rewardLines(originOrder).map((line) => line.priceIncl)).toEqual([-10]);
        expect(round2(originOrder.priceIncl)).toBe(30);
    });

    test("Loyalty reward: the customer's reward stays on the origin order", async () => {
        await Utils.clickTable("1");
        await Utils.clickDisplayedProduct(productA20);
        await Utils.clickDisplayedProduct(productB25);
        const originOrder = store.getOrder();
        originOrder.setPartner(partner);
        await animationFrame();
        originOrder.active_rewards.push({ reward_id: POINTS_REWARD_ID });
        originOrder.recomputeRewards();
        expect(round2(originOrder.priceIncl)).toBe(33.3);
        await Utils.clickPayButton();

        const splitOrder = await splitAndPayShare(store, originOrder, "10");
        expect(splitOrder.priceIncl).toBe(10);
        originOrder.recomputeRewards();
        expect(rewardLines(originOrder)).toHaveLength(2);
        expect(round2(originOrder.priceIncl)).toBe(23.3);
        const loyalty = store.models["loyalty.program"].get(LOYALTY_ID);
        expect(loyalty.getSpentPoints(originOrder)).toBe(50);
    });
});
