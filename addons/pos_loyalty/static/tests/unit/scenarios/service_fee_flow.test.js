import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, waitFor } from "@odoo/hoot-dom";
import { makeMockServer } from "@web/../tests/web_test_helpers";
import { createTestProduct, setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as LoyaltyUiUtils from "@pos_loyalty/../tests/unit/ui_utils";
import * as LoyaltyDataUtils from "@pos_loyalty/../tests/unit/utils";

const Utils = { ...PosUiUtils, ...LoyaltyUiUtils, ...LoyaltyDataUtils };

definePosModels();

describe.current.tags("desktop");

function createDiscountOnOrderProgram(discount) {
    Utils.createLoyaltyProgram({
        rewardValues: [
            {
                description: `${discount}% on your order`,
                discount,
                discount_mode: "percent",
                discount_applicability: "order",
            },
        ],
    });
}

function createPaymentProgram(programType) {
    const { productId } = Utils.createPosProduct({ name: `Top-up ${programType}`, list_price: 50 });
    const { programId } = Utils.createLoyaltyProgram({
        programValues: {
            program_type: programType,
            applies_on: "future",
            trigger_product_ids: [productId],
            is_payment_program: true,
        },
        ruleValues: [
            {
                reward_point_mode: "money",
                product_ids: [productId],
                valid_product_ids: [productId],
            },
        ],
        rewardValues: [
            {
                description: programType === "ewallet" ? "eWallet" : "Gift Card",
                discount: 1,
                discount_mode: "per_point",
                is_global_discount: false,
            },
        ],
    });
    return programId;
}

/**
 * Mounts the PoS with an "Item" at $50 and the given fee presets
 * ([name, type, amount, based_on]): the first one is the order's.
 */
async function setupServiceFee(presets) {
    Utils.createPosProduct({ name: "Item", list_price: 50, taxes_id: [] });
    const store = await setupAndMountPosApp({ use_pricelist: false });
    const { variant: feeProduct } = createTestProduct(store, { name: "Service Fee", price: 0 });
    const records = presets.map(([name, type, amount, basedOn = "pre_discount"]) =>
        store.models["pos.preset"].create({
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
    store.config.use_presets = true;
    store.config.default_preset_id = records[0];
    store.config.available_preset_ids = records;
    await store.selectPreset(records[0]);
    return store;
}

async function expectOrder(store, { total, fee, rewards = [] }) {
    await advanceTime(200);
    await Utils.waitForOrderTotal(store, total, "Unexpected order total");
    const order = store.getOrder();
    expect(order.serviceFeeLines.map((line) => line.priceIncl)).toEqual(fee === null ? [] : [fee]);
    expect(
        order.lines
            .filter((line) => line.is_reward_line)
            .map((line) => [line.reward_id.description, line.priceIncl])
    ).toEqual(rewards);
    if (fee !== null) {
        expect(Utils.hasOrderline({ productName: "Service Fee", price: fee.toFixed(2) })).toBe(
            true
        );
    }
    Utils.expectOrderTotal(total.toFixed(2));
}

test("ServiceFeeGiftCardSingleLineTour: a gift card is no part of the fee base", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    const program = createPaymentProgram("gift_card");
    const store = await setupServiceFee([["Percent 10 before discount", "percent", 0.1]]);
    Utils.createLoyaltyCard({ program_id: program, code: "GIFTCARD", points: 100 });

    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 55, fee: 5 });

    // Its reward line used to join that base and add a second fee line to the order.
    await Utils.enterCode("GIFTCARD");
    await waitFor('.modal:not(.o_inactive_modal):has(.modal-title:contains("Unpaid gift card"))');
    await Utils.confirmDialog();
    await expectOrder(store, { total: 0, fee: 5, rewards: [["Gift Card", -55]] });
});

test("ServiceFeeEWalletCoversFeeTour: an eWallet settles the whole bill, fee included", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    const program = createPaymentProgram("ewallet");
    const partner = Utils.createPartner({ name: "AAAAAAA" });
    Utils.createLoyaltyCard({ program_id: program, partner_id: partner, points: 100 });
    const store = await setupServiceFee([["Percent 10 before discount", "percent", 0.1]]);

    await Utils.selectCustomer("AAAAAAA");
    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 55, fee: 5 });

    // It pays 55, not the 50 of products, and stays out of the base the fee is taken from.
    await Utils.clickControlButton("eWallet Pay");
    await expectOrder(store, { total: 0, fee: 5, rewards: [["eWallet", -55]] });
});

test("ServiceFeeFixedPromotionScalingTour: the cashier's quantity and price of a fixed fee stand", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    createDiscountOnOrderProgram(10);
    const store = await setupServiceFee([["Fixed 10", "fixed", 10]]);

    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 55, fee: 10, rewards: [["10% on your order", -5]] });

    await Utils.clickOrderline("Service Fee");
    await Utils.clickNumpadButtons("3");
    await expectOrder(store, { total: 75, fee: 30, rewards: [["10% on your order", -5]] });

    await Utils.clickNumpadButtons("Price", "4");
    await expectOrder(store, { total: 57, fee: 12, rewards: [["10% on your order", -5]] });
});

test("ServiceFeePromotionExcludesFeeTour: a discount on order is not taken from the fee", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    createDiscountOnOrderProgram(10);
    const store = await setupServiceFee([["Percent 10 before discount", "percent", 0.1]]);

    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 50, fee: 5, rewards: [["10% on your order", -5]] });
});

test("ServiceFeeRewardDeactivationTour: removing the reward recomputes a post-discount fee", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    createDiscountOnOrderProgram(10);
    const store = await setupServiceFee([
        ["Percent 10 after discount", "percent", 0.1, "post_discount"],
    ]);

    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 49.5, fee: 4.5, rewards: [["10% on your order", -5]] });

    // Deleting the reward line emits no event, so the fee used to keep its reduced base.
    await Utils.selectRewardOrderline("10% on your order");
    await Utils.clickNumpad("⌫");
    await expectOrder(store, { total: 55, fee: 5 });
});

test("ServiceFeeFullDiscountTour: a fee survives a promotion covering the whole order", async () => {
    await makeMockServer();
    Utils.clearLoyaltyData();
    createDiscountOnOrderProgram(100);
    const store = await setupServiceFee([
        ["Fixed 10", "fixed", 10],
        ["Percent 10 before discount", "percent", 0.1],
        ["Percent 10 after discount", "percent", 0.1, "post_discount"],
    ]);

    await Utils.clickDisplayedProduct("Item");
    await expectOrder(store, { total: 10, fee: 10, rewards: [["100% on your order", -50]] });

    await Utils.clickControlButton("Fixed 10");
    await Utils.selectPreset("Percent 10 before discount");
    await expectOrder(store, { total: 5, fee: 5, rewards: [["100% on your order", -50]] });

    // After discount, 10% of a fully discounted order is nothing to charge.
    await Utils.clickControlButton("Percent 10 before discount");
    await Utils.selectPreset("Percent 10 after discount");
    await expectOrder(store, { total: 0, fee: null, rewards: [["100% on your order", -50]] });
});
