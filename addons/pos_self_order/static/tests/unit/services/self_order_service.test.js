<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
import { test, describe, expect, beforeEach } from "@odoo/hoot";
import {
    setupSelfPosEnv,
    getFilledSelfOrder,
    addComboProduct,
    mockLNAPermissionCheck,
} from "../utils";
||||||| ebd575f9150137921194f998916b286969f25185
import { test, describe, expect, beforeEach } from "@odoo/hoot";
import { setupSelfPosEnv, getFilledSelfOrder, addComboProduct } from "../utils";
=======
import { test, describe, expect, afterEach, beforeEach } from "@odoo/hoot";
import { setupSelfPosEnv, getFilledSelfOrder, addComboProduct } from "../utils";
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
import { mockDate } from "@odoo/hoot-mock";
import { registry } from "@web/core/registry";
import { definePosSelfModels } from "../data/generate_model_definitions";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";

definePosSelfModels();

test("currentOrder", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const order = store.currentOrder;
    const orders = models["pos.order"].getAll();

    expect(orders).toHaveLength(1);
    expect(order.id).toBe(orders[0].id);

    // no Selected Order
    store.selectedOrderUuid = false;
    expect(store.currentOrder.id).toBe(orders[0].id);
    expect(store.selectedOrderUuid).toBe(orders[0].uuid);

    // no Order
    orders[0].delete();
    expect(models["pos.order"].length).toBe(0);
    expect(store.currentOrder.id).toBe(models["pos.order"].getAll()[0].id);
});

describe("initProducts", () => {
    test("hide special products", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        const tipProductTmpl = models["product.template"].get(1);

        expect(store.config._pos_special_products_ids.includes(tipProductTmpl.id)).toBe(true);

        models["product.template"].get(14).pos_categ_ids = [];
        store.initData();
        const UncategorisedProducts = store.productByCategIds["0"];
        expect(UncategorisedProducts.find((p) => p.id === tipProductTmpl.id)).toBeEmpty();

        tipProductTmpl.pos_categ_ids = [1];
        store.initData();
        const catg1Products = store.productByCategIds[1];
        expect(catg1Products.find((p) => p.id === tipProductTmpl.id)).toBeEmpty();
    });

    test("availableCategories and computeAvailableCategories", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        models["product.template"].get(14).pos_categ_ids = [];
        store.initData();

        store.computeAvailableCategories();
        expect(models["pos.category"].length).toBe(5);
        expect(store.availableCategories).toHaveLength(6); // Uncategorised also added
        expect(store.availableCategories.map((c) => c.id)).toEqual([1, 2, 4, 3, 5, 0]);

        // When all products have categories - Uncategorised should be not there
        models["product.template"]
            .filter((p) => !p.pos_categ_ids.length)
            .forEach((prd) => prd.update({ pos_categ_ids: [2] }));
        store.initData();
        store.computeAvailableCategories();
        expect(store.availableCategories).toHaveLength(5);
        expect(store.availableCategories.map((c) => c.id)).toEqual([1, 2, 4, 3, 5]);

        // Time availability
        const unAvailableCatg = models["pos.category"].get(1);
        unAvailableCatg.update({
            hour_after: 10,
            hour_until: 12,
        });
        mockDate("2025-11-29 18:00:00");
        store.computeAvailableCategories();
        expect(store.availableCategories).toHaveLength(4);
        expect(store.isCategoryAvailable(unAvailableCatg)).toBeEmpty();
    });
});

describe("initHardware", () => {
    test("adds payment terminals", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        const mockTerminalMethod = models["pos.payment.method"].create({
            use_payment_terminal: "mock_terminal",
        });
        class MockTerminal {}
        registry.category("electronic_payment_interfaces").add("mock_terminal", MockTerminal);

        store.initHardware();

        expect(mockTerminalMethod.payment_terminal).toBeInstanceOf(MockTerminal);
    });

    test("initLNA is only called in kiosk mode", async () => {
        const store = await setupSelfPosEnv();
        store.models["pos.printer"].get(1).use_lna = true;

        const lna = mockLNAPermissionCheck();
        store.initHardware();
        expect(lna.wasCalled).toBe(true);

        lna.reset();
        store.config.self_ordering_mode = "mobile";
        store.initHardware();
        expect(lna.wasCalled).toBe(false);
    });
});

test("showComboSelectionPage", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const product = models["product.template"].get(7);
    const combo = models["product.combo"].get(2);
    product.combo_ids = [2];

    const defaultReturnValue = { show: true, selectedCombos: [] };
    expect(store.showComboSelectionPage(product)).toMatchObject(defaultReturnValue);
    // only One choice
    models["product.combo.item"].get(3).delete();
    const showCombo = store.showComboSelectionPage(product);
    expect(showCombo.show).toBe(false);
    expect(showCombo.selectedCombos).toHaveLength(1);
    expect(showCombo.selectedCombos[0].combo_item_id.id).toBe(4);
    // qty_max is more than one
    combo.qty_max = 3;
    expect(store.showComboSelectionPage(product)).toMatchObject(defaultReturnValue);
});

test("createNewOrder", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    {
        expect(store.config.available_preset_ids.length > 1).toBe(true);
        const order = store.createNewOrder();
        expect(order.preset_id).toBeEmpty();
    }
    models["pos.preset"].forEach((p) => p.id !== 1 && p.delete());
    {
        // automatically select the preset if only one is available
        expect(store.config.available_preset_ids).toHaveLength(1);
        const order = store.createNewOrder();
        expect(order.preset_id.id).toBe(1);
    }
});

test("removeLine", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);

    expect(order.lines).toHaveLength(2);
    store.removeLine(order.lines[0]);
    expect(order.lines).toHaveLength(1);
});

test("verifyCart", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    await getFilledSelfOrder(store);
    {
        const result = store.verifyCart();
        expect(result).toBe(true);
        expect(store.currentOrder.lines).toHaveLength(2);
    }
    {
        // with unavailable product
        models["product.product"].get(5).self_order_available = false;
        const result = store.verifyCart();
        expect(result).toBe(false);
        expect(store.currentOrder.lines).toHaveLength(1);
    }
});

test("verifyCart removes lines whose category hour window has closed", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    await getFilledSelfOrder(store);

    models["pos.category"].get(1).update({
        hour_after: 10,
        hour_until: 12,
    });
    mockDate("2025-11-29 18:00:00");

    const result = store.verifyCart();
    expect(result).toBe(false);
    expect(store.currentOrder.lines).toHaveLength(1);
    expect(store.currentOrder.lines[0].product_id.product_tmpl_id.id).toBe(6);
});

test("verifyCart keeps combo choices from unavailable categories", async () => {
    const store = await setupSelfPosEnv();
    const models = store.models;
    const comboLine = await addComboProduct(store);
    const categ1 = models["pos.category"].get(1);
    const categ2 = models["pos.category"].get(2);

    comboLine.combo_line_ids[0].product_id.product_tmpl_id.update({ pos_categ_ids: [categ1] });
    store.config.limit_categories = true;
    store.config.iface_available_categ_ids = [categ2];
    store.initProducts();

    expect(store.verifyCart()).toBe(true);
    expect(store.currentOrder.lines).toHaveLength(3);
});

test("getProductPriceInfo", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);

    const models = store.models;
    const product5 = models["product.template"].get(5);
    const variant5 = models["product.product"].get(5);
    const pricelist = models["product.pricelist"].get(3);
    const inPreset = models["pos.preset"].get(1);
    const outPreset = store.models["pos.preset"].get(2);

    // Template-only call uses first variant lst_price (same default as addToCart).
    const savedList = product5.list_price;
    const savedLst = variant5.lst_price;
    product5.list_price = 1;
    variant5.lst_price = 222;
    expect(store.getProductPriceInfo(product5).pricelist_price).toBe(222);
    product5.list_price = savedList;
    variant5.lst_price = savedLst;

    const product101 = models["product.template"].get(101);
    product101.product_variant_ids[0].lst_price = 12;
    expect(store.getProductPriceInfo(product101).pricelist_price).toBe(10);

    expect(store.getProductPriceInfo(product5).pricelist_price).toBe(100);

    store.config.pricelist_id = pricelist;
    expect(store.getProductPriceInfo(product5).pricelist_price).toBe(10);

    order.setPreset(outPreset);
    expect(store.getProductPriceInfo(product5).pricelist_price).toBe(10);

    const savedPercentPrice = pricelist.item_ids[0].percent_price;
    pricelist.item_ids[0].percent_price = 80;
    inPreset.pricelist_id = pricelist;
    order.setPreset(inPreset);
    expect(store.getProductPriceInfo(product5).pricelist_price).toBe(20);
    pricelist.item_ids[0].percent_price = savedPercentPrice;

    // Fiscal position on the order (via setPreset) must change display price.
    store.config.pricelist_id = false;
    const fpStrip = models["account.fiscal.position"].get(2);
    const savedOutFp = outPreset.fiscal_position_id;
    const savedOutPricelist = outPreset.pricelist_id;
    const savedDefaultFp = store.config.default_fiscal_position_id;
    outPreset.fiscal_position_id = false;
    outPreset.pricelist_id = false;
    store.config.default_fiscal_position_id = false;
    order.setPreset(outPreset);

    const displayWithTaxes = store.getProductDisplayPrice(product5);
    expect(displayWithTaxes).toBe(115);

    outPreset.fiscal_position_id = fpStrip;
    order.setPreset(outPreset);
    const displayAfterStripFp = store.getProductDisplayPrice(product5);
    expect(displayAfterStripFp).toBe(100);
    expect(displayAfterStripFp).not.toBe(displayWithTaxes);

    outPreset.fiscal_position_id = savedOutFp;
    outPreset.pricelist_id = savedOutPricelist;
    store.config.default_fiscal_position_id = savedDefaultFp;
});

describe("addToCart", () => {
    test("simple flow", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        const product5 = models["product.template"].get(5);
        const product6 = models["product.template"].get(6);

        store.addToCart(product5, 2, "");
        expect(store.currentOrder.lines).toHaveLength(1);
        expect(store.currentOrder.lines[0].qty).toBe(2);

        // with same Product
        store.addToCart(product5, 7, "");
        expect(store.currentOrder.lines).toHaveLength(1);
        expect(store.currentOrder.lines[0].qty).toBe(9);

        // with diffrent Product
        store.addToCart(product6, 4, "");
        expect(store.currentOrder.lines).toHaveLength(2);
        expect(store.currentOrder.lines[1].qty).toBe(4);
    });
    test("Combo Products", async () => {
        const store = await setupSelfPosEnv();
        await addComboProduct(store);

        expect(store.currentOrder.lines).toHaveLength(3);
        const [parent, child1, child2] = store.currentOrder.lines;

        expect(parent.combo_parent_id).toBeEmpty();
        expect(parent.combo_line_ids).toHaveLength(2);
        expect(parent.combo_line_ids[0].id).toBe(child1.id);
        expect(parent.combo_line_ids[1].id).toBe(child2.id);

        expect(child1.combo_parent_id.id).toBe(parent.id);
        expect(child2.combo_parent_id.id).toBe(parent.id);

        expect(parent.qty).toBe(2);
        expect(child1.qty).toBe(2);
        expect(child2.qty).toBe(2);
    });

    test("With pricelist acting on variants", async () => {
        const store = await setupSelfPosEnv();
        const productTemplate = store.models["product.template"].get(101);

        store.addToCart(productTemplate, 1, "", [101]);
        store.addToCart(productTemplate, 1, "", [102]);

        expect(store.currentOrder.lines[0].price_unit).toBe(10);
        expect(store.currentOrder.lines[1].price_unit).toBe(15);

        store.currentOrder.removeOrderline(store.currentOrder.lines[0]);
        store.currentOrder.removeOrderline(store.currentOrder.lines[0]);
        expect(store.currentOrder.lines).toHaveLength(0);

        const pricelist = store.models["product.pricelist"].get(101);
        store.config.pricelist_id = pricelist;

        store.addToCart(productTemplate, 1, "", [101]);
        store.addToCart(productTemplate, 1, "", [102]);
        expect(store.currentOrder.lines[0].price_unit).toBe(15);
        expect(store.currentOrder.lines[1].price_unit).toBe(20);
    });

    test("With price_extra for attribute create_variant='no_variant'", async () => {
        const store = await setupSelfPosEnv();
        const productTemplate = store.models["product.template"].get(102);

        store.addToCart(productTemplate, 1, "", [103]);
        store.addToCart(productTemplate, 1, "", [104]);
        expect(store.currentOrder.lines[0].price_unit).toBe(200);
        expect(store.currentOrder.lines[1].price_unit).toBe(210);
    });
});

test("sendDraftOrderToServer", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);

    expect(order.id).toBeOfType("string");
    expect(order.lines).toHaveLength(2);
    expect(order.lines[0].id).toBeOfType("string");
    expect(order.lines[1].id).toBeOfType("string");

    const syncOrder = await store.sendDraftOrderToServer();
    expect(order.id).toBeOfType("number");
    expect(order.lines).toHaveLength(2);
    expect(order.lines[0].id).toBeOfType("number");
    expect(order.lines[1].id).toBeOfType("number");

    expect(syncOrder.id).toBe(order.id);
    expect(store.currentOrder.id).toBe(syncOrder.id);
    // no other order should be created
    expect(store.models["pos.order"].length).toBe(1);
});

test("sendDraftOrderToServer updateLastOrderChange", async () => {
    const store = await setupSelfPosEnv("mobile", "table", "meal");
    const order = await getFilledSelfOrder(store);

    const product1 = store.models["product.template"].get(8);
    await store.addToCart(product1, 1, "");
    await store.sendDraftOrderToServer();
    expect(Object.keys(order.last_order_preparation_change.lines)).toHaveLength(3);
});

describe("setOrderPrices", () => {
    test("Combo products order", async () => {
        const store = await setupSelfPosEnv();
        await addComboProduct(store);

        store.currentOrder.setOrderPrices();
        const [parentLine, comboLine1, comboLine2] = store.currentOrder.lines;

        expect(parentLine.price_subtotal).toBe(0);
        expect(parentLine.price_subtotal_incl).toBe(0);

        expect(comboLine1.price_subtotal).toBe(200);
        expect(comboLine1.price_subtotal_incl).toBe(250);

        expect(comboLine2.price_subtotal).toBe(200);
        expect(comboLine2.price_subtotal_incl).toBe(250);
    });
});

describe("cancelOrder", () => {
    test("Normal cancel order", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        const order = await getFilledSelfOrder(store);

        expect(order.lines).toHaveLength(2);
        expect(models["pos.order"].length).toBe(1);
        expect(models["pos.order.line"].length).toBe(2);

        store.cancelOrder();
        expect(order.lines).toHaveLength(0);
        // Order and lines are deleted
        expect(models["pos.order"].length).toBe(0);
        expect(models["pos.order.line"].length).toBe(0);
        expect(store.selectedOrderUuid).toBeEmpty();
    });
    test("Some line are sent", async () => {
        const store = await setupSelfPosEnv();
        const models = store.models;
        const order = await getFilledSelfOrder(store);
        const line1 = order.lines[0];

        expect(order.lines).toHaveLength(2);
        expect(line1.qty).toBe(3);
        await store.sendDraftOrderToServer();
        order.recomputeChanges();

        const product8 = models["product.template"].get(8);
        store.addToCart(product8, 2, "");
        expect(order.lines).toHaveLength(3);
        expect(models["pos.order.line"].length).toBe(3);

        line1.qty = 6; // 3 qty are sent
        store.cancelOrder();
        // unsent line were deleted
        expect(order.lines).toHaveLength(2);
        expect(line1.qty).toBe(3); // qty reset to 3
        expect(models["pos.order"].length).toBe(1);
        expect(models["pos.order.line"].length).toBe(2);
    });
});

test("cancelBackendOrder", async () => {
    const store = await setupSelfPosEnv();
    const order = await getFilledSelfOrder(store);

    const syncOrder = await store.sendDraftOrderToServer();
    expect(order.id).toBeOfType("number");
    expect(order.lines[0].id).toBeOfType("number");
    expect(order.lines[1].id).toBeOfType("number");
    expect(syncOrder.id).toBe(order.id);

    await store.cancelBackendOrder();

    expect(order.state).toBe("cancel");
    expect(store.router.activeSlot).toBe("default");
});

test("resetCategorySelection", async () => {
    const store = await setupSelfPosEnv();
    store.computeAvailableCategories();
    const [ctg1, ctg2] = store.availableCategories.slice(0, 2);

    // Kiosk Mode
    store.config.self_ordering_mode = "kiosk";
    expect(store.currentCategory.id).toBe(ctg1.id);
    store.currentCategory = ctg2;
    expect(store.currentCategory.id).toBe(ctg2.id);
    store.resetCategorySelection();
    expect(store.currentCategory.id).toBe(ctg1.id);

    // Mobile Mode
    store.config.self_ordering_mode = "mobile";
    store.currentCategory = ctg2;
    expect(store.currentCategory.id).toBe(ctg2.id);
    store.resetCategorySelection();
    expect(store.currentCategory.id).toBe(ctg2.id);

    // On Order Confirmation
    await getFilledSelfOrder(store);
    store.config.self_ordering_mode = "kiosk";
    expect(store.currentCategory.id).toBe(ctg2.id);
    await store.confirmOrder();
    expect(store.currentCategory.id).toBe(ctg1.id);
});

<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
describe("printOrderChanges", () => {
||||||| ebd575f9150137921194f998916b286969f25185
describe("getKioskPrintingCategoriesChanges", () => {
=======
describe("getKioskPrintingCategoriesChanges", () => {
    let ctx;
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
    beforeEach(async () => {
        const store = await setupSelfPosEnv();

        store.config.self_ordering_mode = "kiosk";
        for (const relPrinter of store.models["pos.printer"].getAll()) {
            relPrinter.delete();
        }

        this.posPrinter = store.models["pos.printer"].create({
            product_categories_ids: [],
            pos_config_ids: [store.config],
            printer_type: "epson_epos",
        });

        store.config.preparation_printer_ids = [this.posPrinter];
        await store.ticketPrinter.initPrinters();

        const printedData = [];
        patchWithCleanup(store.ticketPrinter, {
            async generateIframe(template, data) {
                printedData.push(data.changes.data.map((line) => line.name));
                return document.createElement("iframe");
            },
            async generateImage() {
                return "fake_image_data";
            },
            print() {
                return { successful: true };
            },
        });

        this.printedData = printedData;
        this.getPrintedOrderLines = () => {
            expect(this.printedData.length).toBe(1);
            return this.printedData[0];
        };

        const cat1 = store.models["pos.category"].get(1);
        const cat2 = store.models["pos.category"].get(2);
        const cat3 = store.models["pos.category"].get(3);

        const comboTemplate = store.models["product.template"].get(7);
        comboTemplate.pos_categ_ids = [cat3];
        comboTemplate.product_variant_ids[0].pos_categ_ids = [cat3];

        const comboItem1 = comboTemplate.combo_ids[1].combo_item_ids[0];
        const comboItem2 = comboTemplate.combo_ids[0].combo_item_ids[0];

        comboItem1.product_id.pos_categ_ids = [cat1];
        comboItem1.product_id.product_tmpl_id.pos_categ_ids = [cat1];

        comboItem2.product_id.pos_categ_ids = [cat2];
        comboItem2.product_id.product_tmpl_id.pos_categ_ids = [cat2];

        const testProduct1 = store.models["product.template"].get(5);
        testProduct1.pos_categ_ids = [cat1];
        testProduct1.product_variant_ids[0].pos_categ_ids = [cat1];

        const testProduct2 = store.models["product.template"].get(6);
        testProduct2.pos_categ_ids = [cat2, cat3];
        testProduct2.product_variant_ids[0].pos_categ_ids = [cat2, cat3];

        const comboValues = [
            {
                combo_item_id: comboItem1,
                qty: 1,
            },
            {
                combo_item_id: comboItem2,
                qty: 1,
            },
        ];
        store.addToCart(comboTemplate, 1, "", {}, {}, comboValues);
        store.addToCart(testProduct1, 1);
        store.addToCart(testProduct2, 1);

        const orderLines = store.currentOrder.lines;
        expect(orderLines[0].product_id.pos_categ_ids[0]).toBe(cat3);
        expect(orderLines[1].product_id.pos_categ_ids[0]).toBe(cat2);
        expect(orderLines[2].product_id.pos_categ_ids[0]).toBe(cat1);
        expect(orderLines[3].product_id.pos_categ_ids[0]).toBe(cat1);
        expect(orderLines[4].product_id.pos_categ_ids[0]).toBe(cat2);
        expect(orderLines[4].product_id.pos_categ_ids[1]).toBe(cat3);

        ctx = {
            store,
            cat1,
            cat2,
            comboTemplateCat: cat3,
            comboTemplate,
            comboProduct1: comboItem1.product_id,
            comboProduct2: comboItem2.product_id,
            testProduct1,
            testProduct2,
        };
    });
    afterEach(() => {
        ctx = null;
    });

    test("all matching lines", async () => {
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        this.posPrinter.product_categories_ids = [this.cat1, this.cat2];
        await this.store.ticketPrinter.printOrderChanges({ order: this.store.currentOrder });
        const orderLines = this.getPrintedOrderLines();
||||||| ebd575f9150137921194f998916b286969f25185
        const orderLines = this.store._getKioskPrintingCategoriesChanges(this.store.currentOrder, [
            this.cat1,
            this.cat2,
        ]);
=======
        const orderLines = ctx.store._getKioskPrintingCategoriesChanges(ctx.store.currentOrder, [
            ctx.cat1,
            ctx.cat2,
        ]);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
        expect(orderLines.length).toBe(5);
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        expect(orderLines[0]).toInclude(this.comboTemplate.name);
        expect(orderLines[1]).toInclude(this.comboProduct2.name);
        expect(orderLines[2]).toInclude(this.comboProduct1.name);
        expect(orderLines[3]).toInclude(this.testProduct1.name);
        expect(orderLines[4]).toInclude(this.testProduct2.name);
||||||| ebd575f9150137921194f998916b286969f25185
        expect(orderLines[0].product_id.id).toBe(this.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(this.comboProduct2.id);
        expect(orderLines[2].product_id.id).toBe(this.comboProduct1.id);

        expect(orderLines[3].product_id.id).toBe(this.testProduct1.id);
        expect(orderLines[4].product_id.id).toBe(this.testProduct2.id);
=======
        expect(orderLines[0].product_id.id).toBe(ctx.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(ctx.comboProduct2.id);
        expect(orderLines[2].product_id.id).toBe(ctx.comboProduct1.id);

        expect(orderLines[3].product_id.id).toBe(ctx.testProduct1.id);
        expect(orderLines[4].product_id.id).toBe(ctx.testProduct2.id);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
    });

<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
    test("combo lines and other lines are filtered cat1", async () => {
        this.posPrinter.product_categories_ids = [this.cat1];
        await this.store.ticketPrinter.printOrderChanges({ order: this.store.currentOrder });
        const orderLines = this.getPrintedOrderLines();
||||||| ebd575f9150137921194f998916b286969f25185
    test("combo lines and other lines are filtered", async () => {
        let orderLines = this.store._getKioskPrintingCategoriesChanges(this.store.currentOrder, [
            this.cat1,
        ]);

=======
    test("combo lines and other lines are filtered", async () => {
        let orderLines = ctx.store._getKioskPrintingCategoriesChanges(ctx.store.currentOrder, [
            ctx.cat1,
        ]);

>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
        expect(orderLines.length).toBe(3);
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        expect(orderLines[0]).toInclude(this.comboTemplate.name);
        expect(orderLines[1]).toInclude(this.comboProduct1.name);
        expect(orderLines[2]).toInclude(this.testProduct1.name);
    });
||||||| ebd575f9150137921194f998916b286969f25185
        expect(orderLines[0].product_id.id).toBe(this.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(this.comboProduct1.id);
        expect(orderLines[2].product_id.id).toBe(this.testProduct1.id);
=======
        expect(orderLines[0].product_id.id).toBe(ctx.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(ctx.comboProduct1.id);
        expect(orderLines[2].product_id.id).toBe(ctx.testProduct1.id);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8

<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
    test("combo lines and other lines are filtered cat2", async () => {
        this.posPrinter.product_categories_ids = [this.cat2];
        await this.store.ticketPrinter.printOrderChanges({ order: this.store.currentOrder });
        const orderLines = this.getPrintedOrderLines();
||||||| ebd575f9150137921194f998916b286969f25185
        orderLines = this.store._getKioskPrintingCategoriesChanges(this.store.currentOrder, [
            this.cat2,
        ]);
=======
        orderLines = ctx.store._getKioskPrintingCategoriesChanges(ctx.store.currentOrder, [
            ctx.cat2,
        ]);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
        expect(orderLines.length).toBe(3);
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        expect(orderLines[0]).toInclude(this.comboTemplate.name);
        expect(orderLines[1]).toInclude(this.comboProduct2.name);
        expect(orderLines[2]).toInclude(this.testProduct2.name);
||||||| ebd575f9150137921194f998916b286969f25185
        expect(orderLines[0].product_id.id).toBe(this.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(this.comboProduct2.id);
        expect(orderLines[2].product_id.id).toBe(this.testProduct2.id);
=======
        expect(orderLines[0].product_id.id).toBe(ctx.comboTemplate.id);
        expect(orderLines[1].product_id.id).toBe(ctx.comboProduct2.id);
        expect(orderLines[2].product_id.id).toBe(ctx.testProduct2.id);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
    });

    test("no category matches", async () => {
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        const cat = this.store.models["pos.category"].create({
            id: 999,
            name: "Unmatched Category",
        });
        this.posPrinter.product_categories_ids = [cat];
        await this.store.ticketPrinter.printOrderChanges({ order: this.store.currentOrder });
        expect(this.printedData.length).toBe(0);
||||||| ebd575f9150137921194f998916b286969f25185
        const orderLines = this.store._getKioskPrintingCategoriesChanges(this.store.currentOrder, [
            { id: 999 },
        ]);

        expect(orderLines.length).toBe(0);
=======
        const orderLines = ctx.store._getKioskPrintingCategoriesChanges(ctx.store.currentOrder, [
            { id: 999 },
        ]);

        expect(orderLines.length).toBe(0);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
    });

    test("ignores combo root category", async () => {
        // The combo root category is not taken into account for printing, only the categories of the combo items are.
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        this.posPrinter.product_categories_ids = [this.comboTemplateCat];
        await this.store.ticketPrinter.printOrderChanges({ order: this.store.currentOrder });
        const orderLines = this.getPrintedOrderLines();
||||||| ebd575f9150137921194f998916b286969f25185
        const orderLines = this.store._getKioskPrintingCategoriesChanges(this.store.currentOrder, [
            this.comboTemplateCat,
        ]);
=======
        const orderLines = ctx.store._getKioskPrintingCategoriesChanges(ctx.store.currentOrder, [
            ctx.comboTemplateCat,
        ]);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
        expect(orderLines.length).toBe(1);
<<<<<<< 392913d457aca5599f12e66911db501b5fc73758
        expect(orderLines[0]).toInclude(this.testProduct2.name);
||||||| ebd575f9150137921194f998916b286969f25185
        expect(orderLines[0].product_id.id).toBe(this.testProduct2.id);
=======
        expect(orderLines[0].product_id.id).toBe(ctx.testProduct2.id);
>>>>>>> 7968cba92fb152971c4c7fd9d1c4d47bcf5d00d8
    });
});

test("product with single 'is_custom' attr is configurable in 'mobile' mode", async () => {
    const store = await setupSelfPosEnv("mobile");
    const product = store.models["product.template"].get(51);
    product.attribute_line_ids = [product.attribute_line_ids[1]];
    const ptv = product.attribute_line_ids[0].product_template_value_ids;
    expect(ptv.length).toBe(1);
    expect(ptv[0].is_custom).toBe(true);
    expect(!!store.isProductConfigurable(product)).toBe(true);
});

test("product with single 'is_custom' attr is not configurable in 'kiosk' mode", async () => {
    const store = await setupSelfPosEnv();
    const product = store.models["product.template"].get(51);
    product.attribute_line_ids = [product.attribute_line_ids[1]];
    const ptv = product.attribute_line_ids[0].product_template_value_ids;
    expect(ptv.length).toBe(1);
    expect(ptv[0].is_custom).toBe(true);
    expect(!!store.isProductConfigurable(product)).toBe(false);
});

test("product with single 'multi' display_type attr with single choice is configurable in both mode", async () => {
    const store = await setupSelfPosEnv();
    const product = store.models["product.template"].get(52);
    const line = product.attribute_line_ids[0];
    const ptv = line.product_template_value_ids;
    expect(ptv.length).toBe(1);
    expect(ptv[0].is_custom).toBe(false);
    expect(line.attribute_id.display_type).toBe("multi");

    // Kiosk mode
    expect(!!store.isProductConfigurable(product)).toBe(true);

    // Mobile mode
    store.self_ordering_mode = "mobile";
    expect(!!store.isProductConfigurable(product)).toBe(true);
});

test("payment status notification keeps the partner of the order", async () => {
    const store = await setupSelfPosEnv();
    const { uuid } = await getFilledSelfOrder(store);
    await store.sendDraftOrderToServer();
    const order = store.models["pos.order"].getBy("uuid", uuid);
    const signedPartnerId = "7-0123456789abcdef";
    const connectedData = store.models.connectNewData({
        "res.partner": [{ id: signedPartnerId, name: "Demo User" }],
    });
    order.partner_id = connectedData["res.partner"][0];

    const { method: onPaymentStatus } = store.data.channels.find(
        ({ channel }) => channel === "PAYMENT_STATUS"
    );
    onPaymentStatus({
        payment_result: "Success",
        data: {
            "pos.order": [{ id: order.id, uuid, access_token: order.access_token, state: "paid" }],
        },
    });

    expect(order.state).toBe("paid");
    expect(order.partner_id?.id).toBe(signedPartnerId);
    expect(order.partner_id?.name).toBe("Demo User");
});
