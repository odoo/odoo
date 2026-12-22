import { test, describe, expect } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import { makeMockServer } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import {
    addProductLineToOrder,
    createLoyaltyCard,
    createLoyaltyProgram,
    deactivateAllProgramsExcept,
} from "@pos_loyalty/../tests/unit/utils";

definePosModels();

describe.current.tags("desktop");

describe("pos.order - loyalty", () => {
    test("getOrderlines sorts reward lines last", async () => {
        const store = await setupPosEnv();
        // Avoid any auto-applied reward lines so the ordering is controlled by the test.
        deactivateAllProgramsExcept(store, []);
        const order = store.addNewOrder();

        const rewardLine = await addProductLineToOrder(store, order, {
            productId: 5,
            templateId: 5,
        });
        const productLine = await addProductLineToOrder(store, order, {
            productId: 6,
            templateId: 6,
        });
        rewardLine.update({ is_reward_line: true });

        const orderedLines = order.getOrderlines();

        expect(orderedLines[0]).toBe(productLine);
        expect(orderedLines[1]).toBe(rewardLine);
        expect(orderedLines[0].is_reward_line).not.toBe(true);
        expect(orderedLines[1].is_reward_line).toBe(true);
    });

    test("claimed loyalty state survives an IndexedDB round-trip", async () => {
        const store = await setupPosEnv();
        deactivateAllProgramsExcept(store, [8]);
        const order = store.addNewOrder();
        await addProductLineToOrder(store, order);

        // Prevent the auto-apply path so the reward line can only be rebuilt from
        // active_rewards: that's the state a page reload must restore.
        order.disabled_program_ids = [8];
        order.active_rewards = [{ reward_id: 4, qty: 2 }];
        order.active_payment_programs = [{ reward_id: 5, card_id: 3 }];

        // indexed_db.js stores JSON.parse(JSON.stringify(serializeForIndexedDB(record))).
        const restored = JSON.parse(JSON.stringify(order.serializeForIndexedDB()));

        // The entries must round-trip as plain id-based data (no live records).
        expect(restored.active_rewards).toEqual([{ reward_id: 4, qty: 2 }]);
        expect(restored.active_payment_programs).toEqual([{ reward_id: 5, card_id: 3 }]);

        // Simulate a reload: the restored state must be directly consumable by
        // recomputeRewards, which deletes and rebuilds all reward lines.
        order.active_rewards = restored.active_rewards;
        order.recomputeRewards();
        const rewardLines = order
            .getOrderlines()
            .filter((line) => line.is_reward_line && line.reward_id?.id === 4);
        expect(rewardLines.length).toBe(1);
    });

    test("a pricelist-restricted program only applies for its pricelist", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        // Program 8 is an auto discount restricted to pricelist 1.
        deactivateAllProgramsExcept(store, [8]);

        order.setPricelist(models["product.pricelist"].get(1));
        expect(order.appliedPrograms.map((program) => program.id)).toInclude(8);

        // Switching to a pricelist the program doesn't allow drops it.
        order.setPricelist(models["product.pricelist"].get(2));
        expect(order.appliedPrograms.map((program) => program.id)).not.toInclude(8);

        await addProductLineToOrder(store, order);
        await store.selectPricelist(models["product.pricelist"].get(1));
        expect(order.getOrderlines().some((line) => line.is_reward_line)).toBe(true);
        await store.selectPricelist(models["product.pricelist"].get(2));
        expect(order.getOrderlines().some((line) => line.is_reward_line)).toBe(false);
        await store.selectPricelist(models["product.pricelist"].get(1));
        expect(order.getOrderlines().some((line) => line.is_reward_line)).toBe(true);
    });

    test("a cheapest discount reward line excludes fixed tax", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        // Program 8 is an auto cheapest discount (reward 4), restricted to pricelist 1.
        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));

        // Tax #1 becomes a fixed tax, tax #2 stays as percent.
        const fixedTax = models["account.tax"].get(1);
        const percentTax = models["account.tax"].get(2);
        fixedTax.amount_type = "fixed";
        models["product.template"].get(5).taxes_id = [fixedTax, percentTax];

        const reward = models["loyalty.reward"].get(4);
        reward.all_discount_product_ids = [models["product.product"].get(5)];

        await addProductLineToOrder(store, order, { templateId: 5, productId: 5 });
        order.recomputeRewards();

        const rewardLine = order.getOrderlines().find((line) => line.is_reward_line);
        const taxIds = rewardLine.tax_ids.map((tax) => tax.id);
        expect(taxIds).toInclude(percentTax.id);
        expect(taxIds).not.toInclude(fixedTax.id);
    });

    test("a specific discount reward line excludes fixed tax", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));

        const fixedTax = models["account.tax"].get(1);
        const percentTax = models["account.tax"].get(2);
        fixedTax.amount_type = "fixed";
        models["product.template"].get(5).taxes_id = [fixedTax, percentTax];

        const reward = models["loyalty.reward"].get(4);
        reward.discount_applicability = "specific";
        reward.all_discount_product_ids = [models["product.product"].get(5)];

        await addProductLineToOrder(store, order, { templateId: 5, productId: 5 });
        order.recomputeRewards();

        const rewardLine = order.getOrderlines().find((line) => line.is_reward_line);
        const taxIds = rewardLine.tax_ids.map((tax) => tax.id);
        expect(taxIds).toInclude(percentTax.id);
        expect(taxIds).not.toInclude(fixedTax.id);
    });

    test("product-restricted rules only earn points with a valid product", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        order.partner_id = models["res.partner"].get(3);

        // Restrict loyalty rule #1 (program #1, order-mode, 1 point) to product #5 only.
        const rule = models["loyalty.rule"].get(1);
        rule.any_product = false;
        const program = models["loyalty.program"].get(1);

        // Order only contains product #1, which is not valid for the rule: nothing earned.
        await addProductLineToOrder(store, order, { qty: 1 });
        expect(program.getEarnedPoints(order)).toBe(0);

        // Adding the valid product #5 makes the rule apply.
        await addProductLineToOrder(store, order, { templateId: 5, productId: 5 });
        expect(program.getEarnedPoints(order)).toBe(1);
    });

    test("removeOrderline removes a reward line and re-selects the product line", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        // Program 8's auto 100% cheapest discount produces a reward line for product 24.
        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));

        const productLine = await addProductLineToOrder(store, order, {
            productId: 24,
            templateId: 24,
        });
        await store.updateRewards();
        await tick();

        const rewardLine = order.getOrderlines().find((line) => line.is_reward_line);
        expect(order.getOrderlines().length).toBe(2);

        const result = order.removeOrderline(rewardLine);
        expect(result).toBe(true);

        // Removing the reward line disables its program, so it isn't rebuilt.
        const remainingLines = order.getOrderlines();
        expect(remainingLines.length).toBe(1);
        expect(remainingLines[0].id).toBe(productLine.id);
        expect(remainingLines[0].is_reward_line).not.toBe(true);
    });

    test("totalItemQuantity", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        await addProductLineToOrder(store, order);
        const rewardLine = await addProductLineToOrder(store, order);
        rewardLine.is_reward_line = true;

        expect(order._isItemCountExcludedLine(rewardLine)).toBe(true);
        expect(order.totalItemQuantity).toBe(1);
    });

    test("changing partner drops nominative rewards and updates the balance", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        const partner1 = models["res.partner"].get(1);
        const partner2 = models["res.partner"].get(3);
        const program = models["loyalty.program"].get(7); // loyalty, nominative

        store.setPartnerToCurrentOrder(partner1);
        // Card 4 (program 7, partner 1, 3 points) is partner1's balance; nothing earned yet.
        expect(program.getEarnedPoints(order)).toBe(0);
        expect(program.getAvailablePoints(order)).toBe(3);

        // Claim reward 3 (program 7, nominative free product) for partner1; recompute builds
        // the reward line from the program.
        order.active_rewards = [{ reward_id: 3 }];
        await store.updateRewards();
        await tick();
        expect(order.getOrderlines().filter((line) => line.is_reward_line).length).toBeGreaterThan(
            0
        );

        // Switching partner triggers removeNominativeRewards, dropping partner1's rewards
        // and its balance.
        store.setPartnerToCurrentOrder(partner2);
        expect(order.active_rewards).toHaveLength(0);
        expect(order.getOrderlines().filter((line) => line.is_reward_line)).toHaveLength(0);
        expect(program.getAvailablePoints(order)).toBe(0); // partner2 has no program-7 card
    });

    test("a 100% cheapest discount reward line is the product's full tax-included price", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        // Program 8 is an auto 100% cheapest discount, restricted to pricelist 1.
        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));

        const line = await addProductLineToOrder(store, order, {
            productId: 24,
            templateId: 24,
            qty: 1,
        });
        expect(line.prices.total_included).toBe(10);
        expect(line.prices.total_excluded).toBe(8.7);

        await store.updateRewards();
        await tick();

        expect(order.getOrderlines().length).toBe(2);
        const rewardLine = order.getOrderlines().find((orderline) => orderline.is_reward_line);
        expect(rewardLine.prices.total_included).toBe(-10);
    });

    test("an already applied discount reward is not offered again", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));

        // 2 units grant 2 points, the reward costs 1: it auto-applies once.
        await addProductLineToOrder(store, order, { qty: 2 });
        await store.updateRewards();
        await tick();
        expect(order.getOrderlines().filter((line) => line.is_reward_line)).toHaveLength(1);

        // Adding more products doesn't apply the discount a second time.
        await addProductLineToOrder(store, order, { templateId: 5, productId: 5 });
        await store.updateRewards();
        await tick();
        expect(order.getOrderlines().filter((line) => line.is_reward_line)).toHaveLength(1);

        // The applied reward is no longer offered for claiming.
        expect(order.availableRewards.filter(({ reward }) => reward.id === 4)).toHaveLength(0);
    });

    test("stacked specific discounts respect discount_max_amount", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        const models = store.models;
        deactivateAllProgramsExcept(store, [1, 9]);

        const loyalty_program = models["loyalty.program"].get(1);
        const loyalty_reward = models["loyalty.reward"].get(4);

        const code_program = models["loyalty.program"].get(9);
        const code_rule = models["loyalty.rule"].get(3);
        const code_reward = models["loyalty.reward"].get(1);

        // Program 1: a specific discount on product 8, capped at 100.
        loyalty_program.rule_ids = [1];
        loyalty_program.reward_ids = [4];
        loyalty_reward.discount_applicability = "specific";
        loyalty_reward.all_discount_product_ids = [8];
        loyalty_reward.discount_max_amount = 100;

        // Program 9: a with_code ("EXPIRED") specific discount on product 8.
        code_program.rule_ids = [3];
        code_program.reward_ids = [1];
        code_rule.valid_product_ids = [];
        code_rule.reward_point_amount = 10;
        code_rule.minimum_qty = 1;
        code_reward.discount_applicability = "specific";
        code_reward.all_discount_product_ids = [8];
        code_reward.discount_line_product_id = 5;

        store.setPartnerToCurrentOrder(models["res.partner"].get(1));
        order.setPricelist(models["product.pricelist"].get(1));

        await addProductLineToOrder(store, order, {
            productId: 8,
            templateId: 8,
            price_unit: 300,
            qty: 1,
        });

        // Claim program 1's capped discount, then enter program 9's code.
        order.active_rewards = [{ reward_id: loyalty_reward.id }];
        await store.loadCode("EXPIRED");
        order.applyCode("EXPIRED");
        order.recomputeRewards();
        await tick();

        expect(order.getOrderlines().length).toBe(3);
        // Product 8 is 25%-taxed: the with_code 10% reward is -37.5 (10% of 375 incl), and
        // program 1's specific reward is capped at its discount_max_amount of 100.
        expect(order.lines[1].prices.total_included).toBe(-37.5);
        expect(order.lines[2].prices.total_included).toBe(-100);
    });

    test("a loyalty program doesn't give points if the pricelist is not valid", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();

        // Program 7 is a loyalty program, restricted to pricelist 1.
        deactivateAllProgramsExcept(store, [7]);
        const program = models["loyalty.program"].get(7);
        const validPriceList = models["product.pricelist"].get(1);
        const invalidPriceList = models["product.pricelist"].get(2);

        store.setPartnerToCurrentOrder(models["res.partner"].get(1));
        await addProductLineToOrder(store, order, {
            productId: 24,
            templateId: 24,
            qty: 1,
        });

        order.setPricelist(invalidPriceList);
        await store.updateRewards();
        await tick();

        expect(program.getEarnedPoints(order)).toBe(0);

        order.setPricelist(validPriceList);
        await store.updateRewards();
        await tick();

        expect(program.getEarnedPoints(order)).toBe(1);
    });

    test("a claimed reward is dropped when switching to a pricelist its program doesn't allow", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        const hasRewardLine = () =>
            order.getOrderlines().some((line) => line.is_reward_line && line.reward_id?.id === 3);

        order.setPricelist(models["product.pricelist"].get(1));
        store.setPartnerToCurrentOrder(models["res.partner"].get(1));
        order.active_rewards = [{ reward_id: 3 }];
        order.recomputeRewards();
        expect(hasRewardLine()).toBe(true);

        order.setPricelist(models["product.pricelist"].get(2));
        expect(hasRewardLine()).toBe(false);

        order.setPricelist(models["product.pricelist"].get(1));
        expect(hasRewardLine()).toBe(true);
    });

    test("money points count other programs' discounts in the rule domain", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        const rule = models["loyalty.rule"].get(1);
        rule.reward_point_mode = "money";
        const program = models["loyalty.program"].get(1);
        order.partner_id = models["res.partner"].get(3);
        // Program 8 is an auto 100% cheapest discount, restricted to pricelist 1.
        order.setPricelist(models["product.pricelist"].get(1));

        await addProductLineToOrder(store, order, {
            productId: 60,
            templateId: 60,
            price_unit: 100,
        });
        await addProductLineToOrder(store, order, {
            productId: 61,
            templateId: 60,
            price_unit: 10,
        });
        await store.updateRewards();
        await tick();
        const rewardLines = order.getOrderlines().filter((line) => line.is_reward_line);
        expect(rewardLines.map((line) => [line.reward_id.id, line.prices.total_included])).toEqual([
            [4, -10],
        ]);
        expect(program.getEarnedPoints(order)).toBe(100);

        rule.any_product = false;
        rule.valid_product_ids = [
            models["product.product"].get(60),
            models["product.product"].get(61),
        ];
        expect(program.getEarnedPoints(order)).toBe(110);
    });

    test("money points don't count gift card payments", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        const rule = models["loyalty.rule"].get(1);
        rule.reward_point_mode = "money";
        const program = models["loyalty.program"].get(1);
        order.partner_id = models["res.partner"].get(3);
        order.disabled_program_ids = [8];

        await addProductLineToOrder(store, order, {
            productId: 60,
            templateId: 60,
            price_unit: 100,
        });
        // Card 3 is a gift card of program 3, whose reward 5 is the payment.
        await store.applyCode("CARD003");
        await store.updateRewards();
        await tick();
        const rewardLines = order.getOrderlines().filter((line) => line.is_reward_line);
        expect(
            rewardLines.map((line) => [
                line.reward_id.id,
                line.card_id.id,
                line.prices.total_included,
            ])
        ).toEqual([[5, 3, -100]]);
        expect(program.getEarnedPoints(order)).toBe(100);
    });

    test("money points don't count eWallet payments", async () => {
        await makeMockServer();
        const { programId: eWalletProgramId, rewardIds } = createLoyaltyProgram({
            programValues: {
                program_type: "ewallet",
                applies_on: "future",
                is_payment_program: true,
                is_nominative: true,
            },
            rewardValues: [{ discount: 1, discount_mode: "per_point", is_global_discount: false }],
        });
        const eWalletCardId = createLoyaltyCard({
            code: "EW-3",
            partner_id: 3,
            program_id: eWalletProgramId,
            points: 50,
        });
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        const rule = models["loyalty.rule"].get(1);
        rule.reward_point_mode = "money";
        const program = models["loyalty.program"].get(1);
        order.partner_id = models["res.partner"].get(3);
        order.disabled_program_ids = [8];

        await addProductLineToOrder(store, order, {
            productId: 60,
            templateId: 60,
            price_unit: 100,
        });
        await store.applyCode("EW-3");
        await store.updateRewards();
        await tick();
        const rewardLines = order.getOrderlines().filter((line) => line.is_reward_line);
        expect(
            rewardLines.map((line) => [
                line.reward_id.id,
                line.card_id.id,
                line.prices.total_included,
            ])
        ).toEqual([[rewardIds[0], eWalletCardId, -50]]);
        expect(program.getEarnedPoints(order)).toBe(100);
    });

    test("reward lines don't count toward a rule's minimum quantity", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        const rule = models["loyalty.rule"].get(1);
        rule.reward_point_mode = "money";
        rule.minimum_qty = 5;
        const program = models["loyalty.program"].get(1);
        order.partner_id = models["res.partner"].get(1);
        order.disabled_program_ids = [8];

        const productLine = await addProductLineToOrder(store, order, {
            productId: 60,
            templateId: 60,
            qty: 2,
        });
        // Reward 3 is a free pen at 1 point each; partner 1's card holds 3 points for it.
        order.active_rewards.push({ reward_id: 3 });
        await store.updateRewards();
        await tick();
        const rewardLines = () =>
            order
                .getOrderlines()
                .filter((line) => line.is_reward_line)
                .map((line) => [line.reward_id.id, line.qty, line.prices.total_included]);
        expect(rewardLines()).toEqual([[3, 3, 0]]);
        expect(program.getEarnedPoints(order)).toBe(0);

        productLine.setQuantity(5);
        await store.updateRewards();
        await tick();
        expect(rewardLines()).toEqual([[3, 3, 0]]);
        expect(program.getEarnedPoints(order)).toBe(50);
    });

    test("a usage-limited program is neither applied nor offered once its usage is reached", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = store.addNewOrder();
        deactivateAllProgramsExcept(store, [8]);
        order.setPricelist(models["product.pricelist"].get(1));
        const program = models["loyalty.program"].get(8);
        program.limit_usage = true;
        program.max_usage = 1;

        const rewardLines = () => order.getOrderlines().filter((line) => line.is_reward_line);

        await addProductLineToOrder(store, order, { productId: 60, templateId: 60, qty: 2 });
        await store.updateRewards();
        await tick();
        expect(rewardLines()).toHaveLength(1);

        program.total_order_count = 1;
        await store.updateRewards();
        await tick();
        expect(rewardLines()).toHaveLength(0);
        expect(order.availableRewards).toHaveLength(0);
    });
});
