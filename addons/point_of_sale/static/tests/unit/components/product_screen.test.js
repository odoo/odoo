import { describe, test, expect, mockTouch } from "@odoo/hoot";
import {
    manuallyDispatchProgrammaticEvent,
    pointerDown,
    pointerUp,
    queryAll,
    queryOne,
} from "@odoo/hoot-dom";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { makeOrder, setupPosEnv } from "../utils";
import { session } from "@web/session";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { definePosModels } from "../data/generate_model_definitions";
import { LONG_PRESS_DURATION, TOUCH_DELAY } from "@point_of_sale/utils";

definePosModels();

async function mountProductScreen() {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });
    return { store, order, productScreen };
}

test("_getProductByBarcode", async () => {
    const { store, order, productScreen } = await mountProductScreen();
    await productScreen.addProductToOrder(store.models["product.template"].get(5));

    expect(order.displayPrice).toBe(115);
    expect(productScreen.total).toBe("$\u00a0115.00");
    expect(productScreen.items).toBe("1");

    const productByBarcode = await productScreen._getProductByBarcode({ base_code: "test_test" });
    expect(productByBarcode.id).toEqual(5);
});

test("_barcodeProductAction", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    await comp._barcodeProductAction({ base_code: "test_test" });

    expect(order.lines).toHaveLength(1);
    expect(order.lines[0].product_id.id).toBe(5);
});

test("fastValidate", async () => {
    const { store, order, productScreen } = await mountProductScreen();
    const fastPaymentMethod = order.config.fast_payment_method_ids[0];
    await productScreen.addProductToOrder(store.models["product.template"].get(5));

    expect(order.displayPrice).toBe(115);
    expect(productScreen.total).toBe("$\u00a0115.00");
    expect(productScreen.items).toBe("1");

    await productScreen.fastValidate(fastPaymentMethod);

    expect(order.payment_ids[0].payment_method_id).toEqual(fastPaymentMethod);
    expect(order.state).toBe("paid");
    expect(order.amount_paid).toBe(115);
});

test("full slots remain available in POS", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const preset = store.models["pos.preset"].get(2);
    preset.slots_per_interval = 1;

    await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    store.selectPreset(preset);
    await contains(".o_dialog .btn:contains('Tomorrow')").click();

    const fullSlots = queryAll(".preset-slot-button.o_colorlist_numpad.o_colorlist_color_1");
    // Slot keys are UTC: the 12:00 slot (UTC+1) is 11:00 UTC
    const fullSlot = preset.availabilities["2019-03-12"].find(
        (s) => s.time === "2019-03-12 11:00:00"
    );
    expect(fullSlot.isFull).toBe(true);
    expect(fullSlots[0].textContent.trim()).toBe("12:00pm");
});

test("long press on a product opens the product info popup", async () => {
    const { store } = await mountProductScreen();

    patch(store, {
        async onProductInfoClick(product) {
            expect.step(`product-info:${product.id}`);
        },
    });

    const product = queryOne('.product-sortable[data-product-id="5"]');
    await pointerDown(product);
    await advanceTime(LONG_PRESS_DURATION + TOUCH_DELAY + 5);
    await pointerUp(product);
    expect.verifySteps(["product-info:5"]);
});

test("long press on a product opens the product info popup on touch devices", async () => {
    mockTouch(true);
    const { store } = await mountProductScreen();

    patch(store, {
        async onProductInfoClick(product) {
            expect.step(`product-info:${product.id}`);
        },
    });

    const product = queryOne('.product-sortable[data-product-id="5"]');
    await pointerDown(product);
    await advanceTime(LONG_PRESS_DURATION + TOUCH_DELAY + 5);
    expect.verifySteps(["product-info:5"]);
});

test("scrolling the product list on touch devices does not open the product info popup", async () => {
    mockTouch(true);
    const { store } = await mountProductScreen();

    patch(store, {
        async onProductInfoClick(product) {
            expect.step(`product-info:${product.id}`);
        },
    });

    const product = queryOne('.product-sortable[data-product-id="5"]');
    const productList = product.closest(".overflow-y-auto");
    // The list is still scrolling from a previous swipe
    await manuallyDispatchProgrammaticEvent(productList, "scroll");
    await pointerDown(product);
    // The browser takes the gesture over to scroll: no pointerup follows
    await manuallyDispatchProgrammaticEvent(product, "pointercancel", { bubbles: true });
    for (let elapsed = 0; elapsed <= LONG_PRESS_DURATION + TOUCH_DELAY; elapsed += 50) {
        await manuallyDispatchProgrammaticEvent(productList, "scroll");
        await advanceTime(50);
    }
    expect.verifySteps([]);
});

test("simple click on a product adds it to the cart", async () => {
    const { store, order } = await mountProductScreen();

    patch(store, {
        async onProductInfoClick(product) {
            expect.step(`product-info:${product.id}`);
        },
    });

    await contains('.product-sortable[data-product-id="5"]').click();

    expect(order.lines).toHaveLength(1);
    expect(order.lines[0].product_id.product_tmpl_id.id).toBe(5);
    expect.verifySteps([]);
});

test("drag and drop reorders products", async () => {
    const getRenderedProductIds = () =>
        queryAll(".product-sortable").map((product) => Number(product.dataset.productId));

    const { store } = await mountProductScreen();
    const products = store.models["product.template"];
    const categoryTwoProducts = products
        .getAll()
        .filter((product) => product.pos_categ_ids.some((category) => category.id === 2));

    for (const [index, product] of categoryTwoProducts.entries()) {
        product.update({ is_favorite: false, pos_sequence: 100 + index });
    }
    products.get(6).update({ pos_sequence: 10 });
    products.get(8).update({ pos_sequence: 20 });
    products.get(9).update({ pos_sequence: 30 });
    products.get(7).update({ pos_sequence: 40 });
    store.setSelectedCategory(2);
    await animationFrame();

    onRpc("product.template", "set_pos_sequence", (params) => {
        const sequenceById = params.args[0];
        for (const [id, seq] of Object.entries(sequenceById)) {
            expect.step(`product.template:${id}:${seq}`);
        }
        return true;
    });

    const initialRenderedIds = getRenderedProductIds();
    expect(initialRenderedIds.indexOf(6)).toBeLessThan(initialRenderedIds.indexOf(8));
    expect(initialRenderedIds.indexOf(8)).toBeLessThan(initialRenderedIds.indexOf(9));
    expect(initialRenderedIds.indexOf(9)).toBeLessThan(initialRenderedIds.indexOf(7));

    await contains('.product-sortable[data-product-id="6"]').dragAndDrop(
        '.product-sortable[data-product-id="8"]'
    );
    await animationFrame();

    expect.verifySteps(["product.template:6:21"]);
    const reorderedIds = getRenderedProductIds();
    expect(reorderedIds.indexOf(8)).toBeLessThan(reorderedIds.indexOf(6));
    expect(reorderedIds.indexOf(6)).toBeLessThan(reorderedIds.indexOf(9));
    expect(reorderedIds.indexOf(9)).toBeLessThan(reorderedIds.indexOf(7));
    expect(products.get(6).pos_sequence).toBe(21);
});

test("price numpad button follows the restrict price control setting", async () => {
    const { store, productScreen } = await mountProductScreen();
    let loggedCashierId = 2; // Administrator
    patch(store.accessRight, {
        get loggedCashier() {
            return this.data.models["res.users"].get(loggedCashierId);
        },
    });
    const isPriceDisabled = () =>
        Boolean(
            productScreen.getNumpadButtons().find((button) => button.value === "price").disabled
        );

    store.config.restrict_price_control = false;
    expect(isPriceDisabled()).toBe(false);
    store.config.restrict_price_control = true;
    expect(isPriceDisabled()).toBe(false);

    loggedCashierId = 3; // User1
    store.config.restrict_price_control = false;
    expect(isPriceDisabled()).toBe(false);
    store.config.restrict_price_control = true;
    expect(isPriceDisabled()).toBe(true);
});

test("multiplePrinter using mock records", async () => {
    const store = await setupPosEnv();
    const printer = store.ticketPrinter;

    localStorage.setItem(printer.printerStorageKey, "3");
    const defaultPrinter1 = await printer.selectPrinter();
    expect(defaultPrinter1.id).toBe(3);
    localStorage.setItem(printer.printerStorageKey, "4");
    const defaultPrinter2 = await printer.selectPrinter();
    expect(defaultPrinter2.id).toBe(4);
});

test("fastValidate does not validate an empty order", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });

    await productScreen.fastValidate(order.config.fast_payment_method_ids[0]);

    expect(order.state).toBe("draft");
    expect(order.payment_ids.length).toBe(0);
});

test("fastValidate does not add a negative payment when the order is overpaid", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const cash = store.models["pos.payment.method"].get(1);
    const card = store.models["pos.payment.method"].get(2);
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });
    await productScreen.addProductToOrder(store.models["product.template"].get(5));
    const total = order.priceIncl;
    order.addPaymentline(cash).data.setAmount(total + 10);

    await productScreen.fastValidate(card);

    expect(order.state).toBe("draft");
    expect(order.payment_ids.map((p) => [p.payment_method_id.id, p.amount])).toEqual([
        [1, total + 10],
    ]);
    expect(store.router.currentScreen()).toBe("PaymentScreen");
});

test("fastValidate completes a partial payment with the fast payment method", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const cash = store.models["pos.payment.method"].get(1);
    const card = store.models["pos.payment.method"].get(2);
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });
    await productScreen.addProductToOrder(store.models["product.template"].get(5));
    const total = order.priceIncl;
    order.addPaymentline(cash).data.setAmount(1);

    await productScreen.fastValidate(card);

    expect(order.state).toBe("paid");
    expect(order.payment_ids.map((p) => [p.payment_method_id.id, p.amount])).toEqual([
        [1, 1],
        [2, total - 1],
    ]);
});

test("addProductToOrder presets the variant matched by default_code search", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const productTemplate = store.models["product.template"].get(60);
    store.models["product.product"].get(61).default_code = "BELT-M-REF";

    store.session.state = "opened";
    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    store.searchProductWord = "BELT-M-REF";

    await comp.addProductToOrder(productTemplate);

    expect(order.lines[0].product_id.id).toBe(61);
});

test("discarding the product configurator does not open the optional products popup", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const productTemplate = store.models["product.template"].get(60);
    productTemplate.update({
        pos_optional_product_ids: [store.models["product.template"].get(5)],
    });

    store.session.state = "opened";
    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    comp.addProductToOrder(productTemplate);

    expect(order.lines.length).toBe(0);
    expect(document.querySelectorAll(".modal").length).toBe(0);
});

test("search response received after leaving the product screen", async () => {
    const { store, productScreen } = await mountProductScreen();
    const { promise, resolve } = Promise.withResolvers();
    patch(store, { loadNewProducts: () => promise });
    store.searchProductWord = "TEST";
    await animationFrame();
    await contains(".search-more-button button").click();
    expect(store.searchProductDBState.query).toBe("TEST");
    productScreen.__owl__.app.destroy();
    await animationFrame();
    resolve({ "product.product": [] });
    await animationFrame();
    expect(store.searchProductDBState).toBe(null);
});

describe("_barcodeOrderAction", () => {
    const scanOrder = async (productScreen, order) => {
        const code = `http://localhost/?order_uuid=${order?.uuid || "unknown"}&oscan_order=true`;
        await productScreen._barcodeOrderAction({ type: "order", code });
        return code;
    };

    test("opens an unpaid order", async () => {
        const { store, productScreen } = await mountProductScreen();
        const savedOrder = makeOrder(store);
        patch(store.data, { loadServerOrders: async () => [savedOrder] });
        store.ui.startCameraScan();

        await scanOrder(productScreen, savedOrder);

        expect(store.ui.isCameraScanActive()).toBe(false);
        expect(store.getOrder()).toBe(savedOrder);
        expect(store.router.currentScreen()).toBe("ProductScreen");
    });

    test("does not open an unpaid order that is being synced", async () => {
        const { store, order, productScreen } = await mountProductScreen();
        const savedOrder = makeOrder(store);
        patch(store.data, { loadServerOrders: async () => [savedOrder] });
        store.syncingOrders.add(savedOrder.uuid);

        await scanOrder(productScreen, savedOrder);

        expect(store.getOrder()).toBe(order);
    });

    test("shows a paid or cancelled order in the ticket screen", async () => {
        const { store, order, productScreen } = await mountProductScreen();
        for (const state of ["paid", "cancel"]) {
            const scannedOrder = makeOrder(store, { state });
            patch(store.data, { loadServerOrders: async () => [scannedOrder] });

            await scanOrder(productScreen, scannedOrder);

            expect(store.getOrder()).toBe(order);
            expect(store.router.currentScreen()).toBe("TicketScreen");
            expect(store.router.currentScreenParams()).toEqual({
                orderUuid: scannedOrder.uuid,
            });
        }
    });

    test("warns when the order is not found", async () => {
        // The barcode reader only exists with a nomenclature
        patch(session, { nomenclature_id: 1 });
        const { store, order, productScreen } = await mountProductScreen();
        patch(store.data, { loadServerOrders: async () => [] });
        const notFoundCodes = [];
        patch(productScreen.barcodeReader, {
            showNotFoundNotification: (code) => notFoundCodes.push(code.code),
        });

        const code = await scanOrder(productScreen, null);

        expect(notFoundCodes).toEqual([code]);
        expect(store.getOrder()).toBe(order);
    });
});
