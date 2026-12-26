import { test, expect } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv, dialogActions } from "../utils";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

test("_getProductByBarcode", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    await comp.addProductToOrder(store.models["product.template"].get(5));

    expect(order.displayPrice).toBe(3.45);
    expect(comp.total).toBe("$\u00a03.45");
    expect(comp.items).toBe("1");

    const productByBarcode = await comp._getProductByBarcode({ base_code: "test_test" });
    expect(productByBarcode.id).toEqual(5);
});

test("fastValidate", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const fastPaymentMethod = order.config.fast_payment_method_ids[0];
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });
    await productScreen.addProductToOrder(store.models["product.template"].get(5));

    expect(order.displayPrice).toBe(3.45);
    expect(productScreen.total).toBe("$\u00a03.45");
    expect(productScreen.items).toBe("1");

    await productScreen.fastValidate(fastPaymentMethod);

    expect(order.payment_ids[0].payment_method_id).toEqual(fastPaymentMethod);
    expect(order.state).toBe("paid");
    expect(order.amount_paid).toBe(3.45);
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
    order.addPaymentline(cash).data.setAmount(10);

    await productScreen.fastValidate(card);

    expect(order.state).toBe("draft");
    expect(order.payment_ids.map((p) => [p.payment_method_id.id, p.amount])).toEqual([[1, 10]]);
    expect(store.router.state.current).toBe("PaymentScreen");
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
    order.addPaymentline(cash).data.setAmount(1);

    await productScreen.fastValidate(card);

    expect(order.state).toBe("paid");
    expect(order.payment_ids.map((p) => [p.payment_method_id.id, p.amount])).toEqual([
        [1, 1],
        [2, 2.45],
    ]);
});

test("addProductToOrder presets the variant matched by default_code search", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const order = store.getOrder();
    const productTemplate = store.models["product.template"].get(60);
    store.models["product.product"].get(61).default_code = "BELT-M-REF";

    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    store.searchProductWord = "BELT-M-REF";

    await dialogActions(
        () => comp.addProductToOrder(productTemplate),
        [() => click(".modal .btn-primary")]
    );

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

    const comp = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    await dialogActions(
        () => comp.addProductToOrder(productTemplate),
        [() => click(".modal-footer .btn-secondary")]
    );

    expect(order.lines.length).toBe(0);
    expect(document.querySelectorAll(".modal").length).toBe(0);
});

test("search more loads the next page of product templates", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: store.getOrder().uuid },
    });
    const offsets = [];
    patchWithCleanup(store, {
        async loadNewProducts(domain, offset, limit) {
            offsets.push(offset);
            return { "product.product": Array.from({ length: limit * 3 }, () => ({})) };
        },
    });
    store.searchProductWord = "Product";

    await productScreen.onPressEnterKey();
    await productScreen.onPressEnterKey();
    store.searchProductWord = "Other";
    await productScreen.onPressEnterKey();

    expect(offsets).toEqual([0, 30, 0]);
});
