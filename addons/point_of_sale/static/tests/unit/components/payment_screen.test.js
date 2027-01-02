import { test, expect, animationFrame } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { mountWithCleanup, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { session } from "@web/session";
import { patch } from "@web/core/utils/patch";
import { setupPosEnv, getFilledOrder, expectFormattedPrice, addTestTerminals } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { queryOne } from "@odoo/hoot-dom";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { localization } from "@web/core/l10n/localization";
import { currencies } from "@web/core/currency";

definePosModels();

test("Change always incl", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const firstPm = store.models["pos.payment.method"].getFirst();
    order.config.iface_tax_included = "total";
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    await comp.addNewPaymentLine(firstPm);
    order.payment_ids[0].setAmount(1000);
    await animationFrame();
    const total = queryOne(".amount");
    expectFormattedPrice(total.attributes.amount.value, "$ -405.00");
    order.config.iface_tax_included = "subtotal";
    await animationFrame();
    const subtotal = queryOne(".amount");
    expectFormattedPrice(subtotal.attributes.amount.value, "$ -405.00");
});

test("addTip startingValue uses locale decimal separator on overpayment", async () => {
    const store = await setupPosEnv();
    store.config.iface_tipproduct = true;
    patch(localization, { decimalPoint: ",", thousandsSep: "." });

    const order = await getFilledOrder(store);
    const cashPm = store.models["pos.payment.method"].get(1);
    const { data: paymentLine } = order.addPaymentline(cashPm);
    paymentLine.setAmount(1000);
    expect(Math.abs(order.change)).toBe(405);

    let capturedStartingValue;
    const screen = {
        pos: store,
        currentOrder: order,
        env: { services: { localization } },
        dialog: {
            add: (_, props) => {
                capturedStartingValue = props.startingValue;
            },
        },
    };
    await PaymentScreen.prototype.addTip.call(screen);

    const tipAmount = PaymentScreen.prototype.computeNewTip.call(screen, {
        value: capturedStartingValue,
        type: "fixed",
    });
    expect(tipAmount).toBe(405);
});

test("showPaymentMethod", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const customerAccount = store.models["pos.payment.method"].get(3);
    const card = store.models["pos.payment.method"].get(2);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    expect(comp.showPaymentMethod(customerAccount)).toBe(true);
    expect(comp.showPaymentMethod(card)).toBe(true);

    // Pay later methods need the access right
    patch(store.accessRight, {
        get canAccessPaymentMethod() {
            return false;
        },
    });
    expect(comp.showPaymentMethod(customerAccount)).toBe(false);
    expect(comp.showPaymentMethod(card)).toBe(true);

    // The payment method must be available for the order
    order.is_refund = true;
    card.payment_interface = { supports_refunds: false };
    expect(comp.showPaymentMethod(card)).toBe(false);
});

test("displayedPaymentMethods", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal1, terminal2] = addTestTerminals(store);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    // Without default, a single provider button replaces the grouped methods
    const displayed = comp.displayedPaymentMethods;
    expect(displayed.map((pm) => pm.name)).toEqual(["Cash", "Card", "Test Provider"]);
    const providerButton = displayed[2];
    expect(providerButton.isProvider).toBe(true);
    expect(providerButton.provider).toBe("test_terminal");
    expect(providerButton.paymentMethod).toBe(terminal1);
    expect(".paymentmethod:contains('Test Provider')").toHaveCount(1);
    expect(".paymentmethod:contains('Test Terminal')").toHaveCount(0);

    // With a default, only the default method of the provider is displayed
    store.paymentMethods.setDefault("test_terminal", terminal2.id);
    expect(comp.displayedPaymentMethods.map((pm) => pm.name)).toEqual([
        "Cash",
        "Card",
        "Test Terminal 2",
    ]);
    expect(comp.displayedPaymentMethods[2]).toBe(terminal2);
    await animationFrame();
    expect(".paymentmethod:contains('Test Terminal 2')").toHaveCount(1);
    expect(".paymentmethod:contains('Test Terminal 1')").toHaveCount(0);
    expect(".paymentmethod:contains('Test Provider')").toHaveCount(0);
});

test("onClickProvider", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [, terminal2] = addTestTerminals(store);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    let selectedId;
    patch(store.paymentMethods, {
        async selectDefaults(providers) {
            expect(providers).toEqual(["test_terminal"]);
            if (selectedId === undefined) {
                return false;
            }
            this.setDefault("test_terminal", selectedId);
            return true;
        },
    });

    // Cancelled: no payment line
    await comp.onClickProvider("test_terminal");
    expect(order.payment_ids).toHaveLength(0);

    // Confirmed without default: no payment line
    selectedId = false;
    await comp.onClickProvider("test_terminal");
    expect(order.payment_ids).toHaveLength(0);

    // Confirmed with a default: a payment line is added with it
    selectedId = terminal2.id;
    await comp.onClickProvider("test_terminal");
    expect(order.payment_ids).toHaveLength(1);
    expect(order.payment_ids[0].payment_method_id).toBe(terminal2);
});

test("force done dialog closes once the payment ends", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const { data: line } = order.addPaymentline(terminal);
    line.setPaymentStatus("waiting");

    comp.sendForceDone(line);
    await animationFrame();
    line.setPaymentStatus("waitingCard");
    await animationFrame();
    expect(".modal").toHaveCount(1);

    line.setPaymentStatus("done");
    await animationFrame();
    expect(".modal").toHaveCount(0);
});

test("force done dialog on a payment already done", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const { data: line } = order.addPaymentline(terminal);
    line.setPaymentStatus("done");

    comp.sendForceDone(line);
    await animationFrame();
    expect(".modal").toHaveCount(0);
});

const getPaidOrder = async (store, { invoiced = false } = {}) => {
    const order = await getFilledOrder(store);
    if (invoiced) {
        order.setToInvoice(true);
    }
    order.state = "paid";
    return order;
};

const getRefundOrderFor = (store, originalOrder) => {
    const refund = store.addNewOrder();
    refund.is_refund = true;
    refund.refunded_order_id = originalOrder;
    return refund;
};

test("invoice button stays enabled for a refund whose original order was not invoiced", async () => {
    const store = await setupPosEnv();
    const originalOrder = await getPaidOrder(store, { invoiced: false });
    const refundOrder = getRefundOrderFor(store, originalOrder);

    await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: refundOrder.uuid },
    });
    await animationFrame();

    expect(refundOrder.refunded_order_id?.id).toBe(originalOrder.id);
    expect(refundOrder.isToInvoice()).toBe(false);

    const invoiceBtn = queryOne(".js_invoice");
    expect(invoiceBtn.disabled).toBe(false);
});

test("invoice button is enabled for normal orders", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);

    await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    await animationFrame();

    const invoiceBtn = queryOne(".js_invoice");
    expect(invoiceBtn.disabled).toBe(false);
});

test("addTip default amount of a currency without decimals", async () => {
    const store = await setupPosEnv();
    store.config.iface_tipproduct = true;
    patchWithCleanup(currencies[store.config.currency_id.id], { digits: [69, 0] });
    store.currency.decimal_places = 0;

    const order = await getFilledOrder(store);
    order.addPaymentline(store.models["pos.payment.method"].get(1)).data.setAmount(3000);
    expect(Math.abs(order.change)).toBe(2405);

    let startingValue;
    const screen = {
        pos: store,
        currentOrder: order,
        dialog: { add: (_, props) => (startingValue = props.startingValue) },
    };
    await PaymentScreen.prototype.addTip.call(screen);
    const tip = PaymentScreen.prototype.computeNewTip.call(screen, {
        value: startingValue,
        type: "fixed",
    });
    expect(tip).toBe(2405);
});

test("configFastPaymentMethod uses the provider default", async () => {
    const store = await setupPosEnv();
    const [terminal1, terminal2] = addTestTerminals(store);
    terminal1.sequence = -2;
    terminal2.sequence = -1;
    expect(store.configFastPaymentMethod[0]).toBe(terminal1);
    store.paymentMethods.setDefault("test_terminal", terminal2.id);
    expect(store.configFastPaymentMethod[0]).toBe(terminal2);
});

test("validating during a barcode scan does not use the scanned digits as amount", async () => {
    // The buffer only filters fast key sequences outside of test mode.
    patchWithCleanup(session, { test_mode: false });
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const cardPm = store.models["pos.payment.method"].get(2);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    await comp.addNewPaymentLine(cardPm);
    const amountDue = order.totalDue;

    // Validate is clicked while the scanner is still typing the barcode.
    for (const key of "6224") {
        window.dispatchEvent(new KeyboardEvent("keyup", { key }));
        await advanceTime(3);
    }
    await comp.onClickValidate();

    expect(order.payment_ids).toHaveLength(1);
    expect(order.payment_ids[0].getAmount()).toBe(amountDue);
});

test("fast numpad clicks are kept when validating", async () => {
    patchWithCleanup(session, { test_mode: false });
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const cashPm = store.models["pos.payment.method"].get(1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    await comp.addNewPaymentLine(cashPm);

    for (const key of "500") {
        comp.numberBuffer.sendKey(key);
        await advanceTime(3);
    }
    await comp.onClickValidate();

    expect(order.payment_ids[0].getAmount()).toBe(500);
});

test("addTip fixed tip switched to percent shows no currency symbol", async () => {
    const store = await setupPosEnv();
    store.config.iface_tipproduct = true;
    const order = await getFilledOrder(store);
    patchWithCleanup(store, { getTip: () => ({ amount: 45, type: "fixed", value: "45" }) });

    let props;
    const screen = {
        pos: store,
        currentOrder: order,
        dialog: { add: (_, p) => (props = p) },
    };
    await PaymentScreen.prototype.addTip.call(screen);
    expect(props.formatDisplayedValue(props.startingValue, "percent")).toBe("45.00 %");
    const tip = PaymentScreen.prototype.computeNewTip.call(screen, {
        value: props.startingValue,
        type: "fixed",
    });
    expect(tip).toBe(45);
});

test("the payment waits for the order to be synced", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const sync = Promise.withResolvers();
    onRpc("pos.order", "sync_from_ui", async ({ parent }) => {
        await sync.promise;
        return parent();
    });
    await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    expect(store.ui.isBlocked).toBe(false);

    const synced = store.syncAllOrders({ orders: [order] });
    await animationFrame();
    expect(store.ui.isBlocked).toBe(true);

    sync.resolve();
    await synced;
    await animationFrame();
    expect(store.ui.isBlocked).toBe(false);
});

test("the fast payment waits for the order to be synced", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const sync = Promise.withResolvers();
    onRpc("pos.order", "sync_from_ui", async ({ parent }) => {
        await sync.promise;
        return parent();
    });
    const synced = store.syncAllOrders({ orders: [order] });
    await animationFrame();

    const card = store.models["pos.payment.method"].find((pm) => pm.type === "bank");
    const paid = store.validateOrderFast(card);
    await advanceTime(100);
    expect(order.payment_ids).toHaveLength(0);
    expect(store.ui.isBlocked).toBe(true);

    sync.resolve();
    await synced;
    await advanceTime(100);
    await paid;
    expect(store.ui.isBlocked).toBe(false);
    expect(order.payment_ids).toHaveLength(1);
    expect(order.payment_ids[0].pos_order_id).toBe(order);
    expect(order.state).toBe("paid");
});
