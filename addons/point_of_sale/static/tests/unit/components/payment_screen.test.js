import { test, expect, animationFrame, queryAll } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { session } from "@web/session";
import { patch } from "@web/core/utils/patch";
import {
    setupPosEnv,
    getFilledOrder,
    expectFormattedPrice,
    addTestTerminals,
    createPaymentLine,
} from "../utils";
import { PosPayment } from "@point_of_sale/app/models/pos_payment";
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

test("deletePaymentLine", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const cash = store.models["pos.payment.method"].get(1);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    let cancelSuccess;
    const cancelledLines = [];
    patch(PosPayment.prototype, {
        async cancelPayment() {
            cancelledLines.push(this.uuid);
            return cancelSuccess;
        },
    });
    const deleteLine = async (line) => {
        comp.deletePaymentLine(line.uuid);
        await animationFrame();
        return !order.payment_ids.includes(line);
    };

    // Not cancellable: removed at once
    const cashLine = createPaymentLine(store, order, cash);
    expect(cashLine.isCancellable).toBe(false);
    expect(await deleteLine(cashLine)).toBe(true);
    expect(cancelledLines).toHaveLength(0);

    // Cancellable: removed only when the cancel succeeds
    const waitingLine = createPaymentLine(store, order, terminal, {
        payment_status: "waiting_card",
    });
    expect(waitingLine.isCancellable).toBe(true);
    cancelSuccess = false;
    expect(await deleteLine(waitingLine)).toBe(false);
    expect(cancelledLines).toEqual([waitingLine.uuid]);

    cancelSuccess = true;
    expect(await deleteLine(waitingLine)).toBe(true);
    expect(cancelledLines).toEqual([waitingLine.uuid, waitingLine.uuid]);
});

test("deleting a line of unknown outcome keeps it unknown when the cancel request fails", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    patchWithCleanup(terminal.payment_interface, {
        async sendPaymentCancel() {
            throw new Error("Terminal unreachable");
        },
    });
    const line = createPaymentLine(store, order, terminal, { payment_status: "unknown" });
    expect.errors(1);

    comp.deletePaymentLine(line.uuid);
    await animationFrame();

    expect(order.payment_ids).toInclude(line);
    expect(line.payment_status).toBe("unknown");
    expect.verifyErrors(["Terminal unreachable"]);
});

test("addNewPaymentLine selects the unsettled line of the same method", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    await comp.addNewPaymentLine(terminal);
    expect(order.payment_ids).toHaveLength(1);
    const line = order.payment_ids[0];

    for (const status of ["pending", "failed", "waiting_card", "unknown"]) {
        line.payment_status = status;
        order.uiState.selected_paymentline_uuid = null;
        await comp.addNewPaymentLine(terminal);
        expect(order.payment_ids).toHaveLength(1);
        expect(line.isSelected()).toBe(true, { message: `${status} line is selected` });
    }

    // A done line is settled: the method can be used again
    line.payment_status = "done";
    await comp.addNewPaymentLine(terminal);
    expect(order.payment_ids).toHaveLength(2);
});

test("addNewPaymentLine does not select the line of another method", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal1, terminal2] = addTestTerminals(store);
    const line = createPaymentLine(store, order, terminal1, { payment_status: "waiting_card" });
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const dialogs = [];
    patchWithCleanup(comp.dialog, {
        add: (_component, props) => dialogs.push(props),
    });

    await comp.addNewPaymentLine(terminal2);
    expect(order.payment_ids).toHaveLength(1);
    expect(line.isSelected()).toBe(false);
    expect(dialogs.map((dialog) => dialog.body)).toEqual([
        "There is already an electronic payment in progress.",
    ]);
});

test("payment method button is dimmed only when it cannot be used", async () => {
    const store = await setupPosEnv();
    const otherOrder = await getFilledOrder(store);
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const button = `.paymentmethod:contains("${terminal.name}")`;
    expect(button).not.toHaveClass("opacity-50");

    // In use by another order: tapping it shows an error
    createPaymentLine(store, otherOrder, terminal, { payment_status: "waiting_card" });
    await animationFrame();
    expect(button).toHaveClass("opacity-50");

    // This order has a line of the method too: tapping it selects that line
    createPaymentLine(store, order, terminal, { payment_status: "waiting_card" });
    await animationFrame();
    expect(button).not.toHaveClass("opacity-50");
});

test("onNewTip", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const paymentline = createPaymentLine(store, order, card);

    const tips = [];
    const notifications = [];
    patch(store, {
        async setTip(tipAmount) {
            tips.push(tipAmount);
        },
    });
    patch(comp, {
        computeNewTip: ({ value }) => value,
    });
    patch(comp.notification, {
        add: (message) => notifications.push(message),
    });

    // No value: nothing happens
    await comp.onNewTip({ newValue: undefined, type: "fixed", currentTipAmount: 0, change: 0 });
    expect(tips).toEqual([]);

    // No selected line: the tip is only set on the order
    await comp.onNewTip({ newValue: 2, type: "fixed", currentTipAmount: 0, change: 0 });
    expect(tips).toEqual([2]);
    expect(paymentline.getAmount()).toBe(10);

    // Same tip as before: the selected line is left alone
    order.selectPaymentline(paymentline);
    await comp.onNewTip({ newValue: 2, type: "fixed", currentTipAmount: 2, change: 0 });
    expect(tips).toEqual([2, 2]);
    expect(paymentline.getAmount()).toBe(10);

    // Line not editable: the cashier is notified and the line is left alone
    paymentline.payment_status = "waiting_card";
    await comp.onNewTip({ newValue: 3, type: "fixed", currentTipAmount: 2, change: 0 });
    expect(tips).toEqual([2, 2, 3]);
    expect(notifications).toHaveLength(1);
    expect(paymentline.getAmount()).toBe(10);

    // No change: the tip difference is added to the line
    paymentline.payment_status = null;
    await comp.onNewTip({ newValue: 2, type: "fixed", currentTipAmount: undefined, change: 0 });
    expect(paymentline.getAmount()).toBe(12);

    // Editable status of a payment interface: the tip difference is added to the line
    paymentline.payment_status = "failed";
    await comp.onNewTip({ newValue: 5, type: "fixed", currentTipAmount: 2, change: -1 });
    expect(paymentline.getAmount()).toBe(15);

    // Change covers part of the tip: only the rest is added to the line
    await comp.onNewTip({ newValue: 9, type: "fixed", currentTipAmount: 5, change: 1 });
    expect(paymentline.getAmount()).toBe(18);

    // Change covers the whole tip: the line is left alone
    await comp.onNewTip({ newValue: 10, type: "fixed", currentTipAmount: 9, change: 3 });
    expect(paymentline.getAmount()).toBe(18);
    expect(notifications).toHaveLength(1);
});

test("force done dialog closes once the payment ends", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [terminal] = addTestTerminals(store, 1);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    const { data: line } = order.addPaymentline(terminal);
    line.payment_status = "waiting";

    comp.sendForceDone(line);
    await animationFrame();
    line.payment_status = "waiting_card";
    await animationFrame();
    expect(".modal").toHaveCount(1);

    line.payment_status = "done";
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
    line.payment_status = "done";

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

test.tags("desktop");
test("payment methods: select a payment currency", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const paymentMethod = store.models["pos.payment.method"].get(1);
    const euro = store.models["res.currency"].get(125);

    paymentMethod.currency_ids = [euro];

    await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    const currencyButtons = queryAll(".paymentmethod button");
    expect(currencyButtons).toHaveLength(2);
    expect(currencyButtons[0].querySelector(".text-center")).toHaveText("USD");
    expect(currencyButtons[1].querySelector(".text-center")).toHaveText("EUR");

    await currencyButtons[1].click();
    await animationFrame();

    expect(order.payment_ids).toHaveLength(1);
    expect(order.payment_ids[0].payment_method_id).toBe(paymentMethod);
    expect(order.payment_ids[0].currency).toBe(euro);
    expect(currencyButtons[1]).toHaveClass("border-primary");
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
