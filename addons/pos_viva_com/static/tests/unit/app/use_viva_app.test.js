import { expect, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { useVivaApp, vivaAppRequest } from "@pos_viva_com/app/hooks/use_viva_app";

definePosModels();

class Host extends Component {
    static template = xml`<div/>`;
    setup() {
        this.vivaApp = useVivaApp();
    }
}

async function mountVivaApp() {
    const store = await setupPosEnv();
    const viva = store.models["pos.payment.method"].get(2);
    viva.payment_provider = "viva_com";
    const order = await getFilledOrder(store);
    store.setOrder(order);
    const host = await mountWithCleanup(Host);
    return { store, viva, order, host };
}

test("the Viva.com app is opened with its options and the payment callback", async () => {
    const { store, viva, order, host } = await mountVivaApp();
    const opened = [];
    patch(window, { open: (url) => opened.push(url) });

    await host.vivaApp.start(viva);

    expect(opened).toHaveLength(1);
    const params = new URL(opened[0]).searchParams;
    expect(params.get("callback")).toBe(
        `${location.origin}/pos_viva_com/${store.config.id}/payment/${order.uuid}`
    );
    expect(params.get("clientTransactionId")).toBe(order.payment_ids.at(-1).uuid);
    expect(params.get("show_receipt")).toBe("true");
    expect(params.get("show_transaction_result")).toBe("true");
    expect(params.get("show_rating")).toBe("true");
});

test("a rejected Viva.com app launch removes the waiting payment line", async () => {
    const { store, viva, order, host } = await mountVivaApp();
    patch(vivaAppRequest, {
        async open() {
            throw new Error("Viva.com app unavailable");
        },
    });
    const dialogs = [];
    patch(store.dialog, { add: (component, props) => dialogs.push(props.title) });

    await host.vivaApp.start(viva);

    expect(dialogs).toEqual(["Viva Wallet Payment Error"]);
    expect(order.payment_ids).toHaveLength(0);
});

const ORDER_CODE = "9315097989016751";

/**
 * Refund, through the Viva.com app, an order paid with Viva.com or with cash.
 * Returns the parameters of the URL that opens the app.
 */
async function refundInVivaApp(paidWith, orderCode) {
    const lookups = [];
    onRpc("pos.payment", "viva_com_get_order_code", ({ args }) => {
        lookups.push(args[0]);
        return orderCode;
    });
    const { store, viva, order: original, host } = await mountVivaApp();
    const cash = store.models["pos.payment.method"].find((pm) => pm.type === "cash");
    const originalMethod = paidWith === "viva" ? viva : cash;
    original.addPaymentline(originalMethod).data.transaction_id = "original-transaction-id";
    await store.syncAllOrders({ orders: [original] });

    const refund = store.addNewOrder();
    refund.is_refund = true;
    const originalLine = original.lines[0];
    store.models["pos.order.line"].create({
        qty: -1,
        price_unit: originalLine.price_unit,
        product_id: originalLine.product_id,
        order_id: refund,
        tax_ids: originalLine.tax_ids.map((tax) => ["link", tax]),
        refunded_orderline_id: originalLine,
        price_type: "automatic",
    });
    store.setOrder(refund);
    const opened = [];
    patch(vivaAppRequest, { open: (url) => opened.push(url) });

    await host.vivaApp.start(viva, true);

    return {
        params: new URL(opened[0]).searchParams,
        originalPayment: original.payment_ids[0],
        refundPayment: refund.payment_ids[0],
        lookups,
    };
}

test("app refund of a Viva.com payment refunds the original transaction", async () => {
    const { params, originalPayment, refundPayment, lookups } = await refundInVivaApp(
        "viva",
        ORDER_CODE
    );
    expect(lookups).toEqual([[originalPayment.id]]);
    expect(params.get("action")).toBe("cancel");
    expect(params.get("orderCode")).toBe(ORDER_CODE);
    expect(params.get("clientTransactionId")).toBe(refundPayment.uuid);
});

test("app refund falls back to an unreferenced refund without an order code", async () => {
    const { params } = await refundInVivaApp("viva", false);
    expect(params.get("action")).toBe("unreferenced_refund");
    expect(params.has("orderCode")).toBe(false);
});

test("app refund of an order not paid with Viva.com is unreferenced", async () => {
    const { params, lookups } = await refundInVivaApp("cash", ORDER_CODE);
    expect(lookups).toEqual([]);
    expect(params.get("action")).toBe("unreferenced_refund");
    expect(params.has("orderCode")).toBe(false);
});
