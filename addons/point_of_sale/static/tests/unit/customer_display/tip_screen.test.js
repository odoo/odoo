import { animationFrame, expect, runAllTimers, test, waitFor } from "@odoo/hoot";
import { definePosModels } from "../data/generate_model_definitions";
import {
    TIP_DISPLAY,
    TIP_TERMINAL,
    askLargeTip,
    clickButton,
    clickPercentage,
    enterTipOnNumpad,
    expectTip,
    setupTipScreen,
} from "./utils";
import { patch } from "@web/core/utils/patch";
import { contains } from "@web/../tests/web_test_helpers";

definePosModels();

test("customer display mirrors the tip screen both ways and validates actions", async () => {
    const { store, order, screen, display } = await setupTipScreen();
    expect(`${TIP_TERMINAL} h2`).toHaveText("Add a tip");
    expect(`${TIP_DISPLAY} h2`).toHaveText("Would you like to leave a tip?");
    expect(`${TIP_DISPLAY} .percentage-amounts button`).toHaveCount(3);
    expect(`${TIP_DISPLAY} button.settle`).not.toBeEnabled();
    // Reopened later (ticket screen, floor plan), the order's saved props are used:
    // the customer has left, so it must not reach the display again.
    expect(order.getCurrentScreenData().props).not.toInclude("fromPayment");

    // Customer actions count as activity on the terminal, which stays unlocked.
    let idleResets = 0;
    store.idleTimer = { reset: () => idleResets++ };
    await clickPercentage(TIP_DISPLAY, "20%");
    await animationFrame();
    expect(idleResets).toBe(1);
    expectTip(TIP_TERMINAL, { percentage: "20%" });
    expectTip(TIP_DISPLAY, { percentage: "20%" });
    expect(`${TIP_DISPLAY} button.settle`).toBeEnabled();

    screen.selectTip(screen.percentageTips[0]);
    await animationFrame();
    expectTip(TIP_DISPLAY, { percentage: "10%" });

    await enterTipOnNumpad(TIP_DISPLAY, "5");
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

    sendTip({ orderUuid: order.uuid, action: "input", amount: "7" });
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 7 });

    // The cashier enters an amount with the numpad too.
    await enterTipOnNumpad(TIP_TERMINAL, "8");
    await animationFrame();
    expectTip(TIP_TERMINAL, { amount: 8 });
    expectTip(TIP_DISPLAY, { amount: 8 });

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

    // An amount the terminal has not echoed yet is dropped when the tip screen closes.
    patch(display, { async sendAction() {} });
    await enterTipOnNumpad(TIP_DISPLAY, "3");
    expectTip(TIP_DISPLAY, { amount: 3 });
    display._onDataReceived(JSON.stringify({ tipScreen: false }));
    await animationFrame();
    // A display that reloads announces itself with a new id, and gets the tip screen again,
    // even if the terminal didn't hear the old one leave.
    store.customerDisplay.trackDevice({ action: "ADD", device_id: "reloaded-display" });
    await animationFrame();
    expectTip(TIP_DISPLAY, { percentage: "20%" });

    // A restarted terminal pings its displays: the tip screen goes away.
    display._onPing();
    await animationFrame();
    expect(TIP_DISPLAY).toHaveCount(0);
});

test("terminal saves No Tip even when the customer's amount arrives meanwhile", async () => {
    const { store, order } = await setupTipScreen();
    // The server answers slowly, as over a real network.
    const written = Promise.withResolvers();
    patch(store.data, {
        async write() {
            await written.promise;
            return super.write(...arguments);
        },
    });

    await enterTipOnNumpad(TIP_DISPLAY, "1");
    await clickButton(TIP_TERMINAL, "no-tip");
    // A newer amount from the customer arrives while No Tip saves.
    store.customerDisplay._onAction({
        type: "tip",
        data: { orderUuid: order.uuid, action: "input", amount: "12" },
    });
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
    // The customer's numpad closes once the tip is settled.
    await contains(`${TIP_DISPLAY} input`).click();
    await waitFor(".pos-number-popup");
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
    expect(".pos-number-popup").toHaveCount(0);
    expect(order.tip_amount).toBeCloseTo(expectedTip, { margin: 0.01 });
    const tipProduct = store.config.tip_product_id;
    expect(order.lines.filter((line) => line.product_id.id === tipProduct.id)).toHaveLength(1);
});

test("large tip confirmation on the display", async () => {
    const { order } = await setupTipScreen();
    await askLargeTip();
    expect(".modal .modal-title").toHaveText("Are you sure?");
    expect(".modal .modal-body").toHaveText(
        /This tip is more than 30% of your order. Leave a tip of \$\s1,000\.00\?/
    );

    await clickButton(".modal", "btn-secondary");
    await animationFrame();
    expect(".modal").toHaveCount(0);
    expect(order.is_tipped).toBe(undefined);

    // The cashier changing the tip closes the customer's confirmation.
    await askLargeTip();
    await clickPercentage(TIP_TERMINAL, "10%");
    await animationFrame();
    expect(".modal").toHaveCount(0);
    expectTip(TIP_TERMINAL, { percentage: "10%" });

    // Also asked when the cashier entered the amount.
    await enterTipOnNumpad(TIP_TERMINAL, "1000");
    await clickButton(TIP_DISPLAY, "settle");
    await waitFor(".modal .modal-title:contains(Are you sure?)");
    await clickButton(".modal", "btn-primary");
    await runAllTimers();
    expect(".modal").toHaveCount(0);
    expect(order.tip_amount).toBe(1000);
});
