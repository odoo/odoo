import { animationFrame, expect, queryOne, runAllTimers, test, waitFor } from "@odoo/hoot";
import { CustomerDisplayPlugin } from "@point_of_sale/customer_display/customer_display_plugin";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { definePosModels } from "../data/generate_model_definitions";
import {
    TIP_DISPLAY,
    TIP_TERMINAL,
    askLargeTip,
    clickButton,
    clickPercentage,
    expectTip,
    setupCustomerDisplay,
    setupTipScreen,
    showTipScreenOnDisplay,
    typeOnDisplay,
} from "./utils";
import { patch } from "@web/core/utils/patch";

definePosModels();

test("customer display mirrors the tip screen both ways and validates actions", async () => {
    const { store, order, screen } = await setupTipScreen();
    expect(`${TIP_TERMINAL} h2`).toHaveText("Add a tip");
    expect(`${TIP_DISPLAY} h2`).toHaveText("Would you like to leave a tip?");
    expect(`${TIP_DISPLAY} .percentage-amounts button`).toHaveCount(3);
    expect(`${TIP_DISPLAY} button.settle`).not.toBeEnabled();

    await clickPercentage(TIP_DISPLAY, "20%");
    await animationFrame();
    expectTip(TIP_TERMINAL, { percentage: "20%" });
    expectTip(TIP_DISPLAY, { percentage: "20%" });
    expect(`${TIP_DISPLAY} button.settle`).toBeEnabled();

    screen.selectTip(screen.percentageTips[0]);
    await animationFrame();
    expectTip(TIP_DISPLAY, { percentage: "10%" });

    await typeOnDisplay("5");
    await runAllTimers();
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 5 });

    // Through the BroadcastChannel fallback, only valid actions for this order apply.
    const sendTip = (data) =>
        store.customerDisplay.actionChannel.onmessage(
            new MessageEvent("message", { data: { type: "tip", data } })
        );
    sendTip({ orderUuid: "other", action: "input", amount: "9" });
    sendTip({ orderUuid: order.uuid, action: "input", amount: "-1" });
    sendTip({ orderUuid: order.uuid, action: "input", amount: "abc" });
    sendTip({ orderUuid: order.uuid, action: "select", percentage: "99%" });
    // Not a valid amount for the tip parser.
    sendTip({ orderUuid: order.uuid, action: "input", amount: "1e2" });
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 5 });

    // On the terminal, a rejected value does not stay in the input.
    const input = queryOne(`${TIP_TERMINAL} input`);
    input.value = "-5";
    input.dispatchEvent(new Event("input"));
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 5 });

    sendTip({ orderUuid: order.uuid, action: "input", amount: "7" });
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 7 });

    // Once the typed amount reached the terminal, the cashier's choice shows on the display.
    await clickPercentage(TIP_TERMINAL, "20%");
    await animationFrame();
    expectTip(TIP_DISPLAY, { percentage: "20%" });

    // If the cashier changes again before the display receives it, the customer settles what they see.
    const unpatchSend = patch(store.customerDisplay, { send() {} });
    await clickPercentage(TIP_TERMINAL, "10%");
    await animationFrame();
    expectTip(TIP_DISPLAY, { percentage: "20%" });
    unpatchSend();

    await clickButton(TIP_DISPLAY, "settle");
    await runAllTimers();
    expect(order.tip_amount).toBeCloseTo(screen.percentageTips[1].inputTipAmount, {
        margin: 0.01,
    });
});

test("display drops the typed tip when the tip screen closes or changes order", async () => {
    // Display only: on a real till, the terminal has left its tip screen by then.
    const [, , display] = await setupCustomerDisplay();
    const sent = [];
    patch(CustomerDisplayPlugin.prototype, {
        async sendAction(type, data) {
            sent.push(data);
        },
    });

    showTipScreenOnDisplay(display, "order-a");
    await animationFrame();
    await typeOnDisplay("5");

    // The tip screen closes before the typed amount is sent: it is never sent.
    display._onDataReceived(JSON.stringify({ tipScreen: false }));
    await animationFrame();
    await runAllTimers();
    expect(sent).toEqual([]);

    // The next order's tip screen does not show the previous customer's amount.
    showTipScreenOnDisplay(display, "order-b");
    await animationFrame();
    expectTip(TIP_DISPLAY, { amount: NaN });
    expect(`${TIP_DISPLAY} button.settle`).not.toBeEnabled();

    // A restarted terminal pings its displays: the tip screen goes away.
    display._onPing();
    await animationFrame();
    expect(TIP_DISPLAY).toHaveCount(0);
});

test("terminal saves No Tip even when the customer's typing arrives meanwhile", async () => {
    const { store, order } = await setupTipScreen();
    // The server answers slowly, as over a real network.
    const written = Promise.withResolvers();
    patch(store.data, {
        async write() {
            await written.promise;
            return super.write(...arguments);
        },
    });

    // The customer keeps raising the amount on the display.
    await typeOnDisplay("1");
    await runAllTimers();
    await typeOnDisplay("12");
    // Meanwhile the cashier picks No Tip on the terminal; the "12" arrives while it saves.
    await clickButton(TIP_TERMINAL, "no-tip");
    await runAllTimers();
    // While it saves, the terminal's tip can no longer be changed.
    expect(`${TIP_TERMINAL} .percentage-amounts button`).not.toBeEnabled();
    expect(`${TIP_TERMINAL} input`).not.toBeEnabled();
    written.resolve();
    await animationFrame();

    expect(order.tip_amount).toBe(0);
    expectTip(TIP_TERMINAL, { amount: 0 });
});

test("customer settles the tip from the display, only once", async () => {
    const { store, order, screen } = await setupTipScreen();
    let validations = 0;
    patch(screen, {
        async validateTip() {
            validations++;
            return super.validateTip(...arguments);
        },
    });
    await clickPercentage(TIP_DISPLAY, "10%");
    await animationFrame();
    const expectedTip = screen.percentageTips[0].inputTipAmount;
    const settles = [
        screen.onCustomerDisplayAction({
            orderUuid: order.uuid,
            action: "settle",
            percentage: "10%",
        }),
        screen.settle(),
    ];
    await Promise.all(settles);
    await runAllTimers();

    expect(validations).toBe(1);
    expect(order.tip_amount).toBeCloseTo(expectedTip, { margin: 0.01 });
    const tipProduct = store.config.tip_product_id;
    expect(order.lines.filter((line) => line.product_id.id === tipProduct.id)).toHaveLength(1);
});

test("large tip confirmation on the display", async () => {
    const { store, order, display } = await setupTipScreen();
    patch(OrderPaymentValidation.prototype, {
        async finalizeValidation() {
            expect.step("finalize");
            return super.finalizeValidation(...arguments);
        },
    });
    await askLargeTip();
    expect(".modal .modal-title").toHaveText("Are you sure?");
    expect(".modal .modal-body").toHaveText(
        /more than 30% of the order's total amount. Are you sure of this tip amount\?/
    );

    await clickButton(".modal", "btn-secondary");
    await animationFrame();
    expect(".modal").toHaveCount(0);
    expect(order.is_tipped).toBe(false);

    // While the customer's answer is on its way, a terminal update does not ask again.
    await askLargeTip();
    // Block sendAction so the terminal doesn't receive the answer yet (simulates network delay).
    const unpatchSendAction = patch(display, { async sendAction() {} });
    await clickButton(".modal", "btn-primary");
    // Terminal sends an update while still waiting for the answer; modal must stay closed.
    store.customerDisplay.send({ updated: true });
    await animationFrame();
    expect(".modal").toHaveCount(0);
    // Restore sendAction so later steps in this test can reach the terminal again.
    unpatchSendAction();

    // The terminal stays usable while the customer answers: the cashier takes over.
    await clickPercentage(TIP_TERMINAL, "10%");
    await animationFrame();
    expect(".modal").toHaveCount(0);
    expectTip(TIP_TERMINAL, { percentage: "10%" });

    await askLargeTip();
    await clickButton(".modal", "btn-primary");
    await runAllTimers();
    expect(".modal").toHaveCount(0);
    expect(order.tip_amount).toBe(1000);
    // Settled three times, the order is still finalized only once.
    expect.verifySteps(["finalize"]);
});

test("cashier retries settling after the order failed to sync", async () => {
    const { order, screen } = await setupTipScreen();
    let attempt = 0;
    patch(OrderPaymentValidation.prototype, {
        async finalizeValidation() {
            expect.step("finalize");
            attempt++;
            if (attempt === 1) {
                throw new Error("Cashbox failed");
            }
            return attempt > 2 && super.finalizeValidation(...arguments);
        },
    });
    await clickPercentage(TIP_TERMINAL, "10%");
    // A failed finalization is retried as well.
    await screen.settle().catch(() => expect.step("error"));
    await clickButton(TIP_TERMINAL, "settle");
    await waitFor(".modal");
    expect(".modal .modal-title").toHaveText("Unsynced order");
    await clickButton(".modal", "btn-primary");

    await clickButton(TIP_TERMINAL, "settle");
    await runAllTimers();
    expect(order.is_tipped).toBe(true);
    expect.verifySteps(["finalize", "error", "finalize", "finalize"]);
});
