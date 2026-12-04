import { expect, runAllTimers, waitFor } from "@odoo/hoot";
import { untrack } from "@odoo/owl";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { CustomerDisplay } from "@point_of_sale/customer_display/customer_display";
import { CustomerDisplayPlugin } from "@point_of_sale/customer_display/customer_display_plugin";
import { CustomerDisplayTerminalPlugin } from "@point_of_sale/app/plugins/customer_display_terminal_plugin";
import { TipScreen } from "@point_of_sale/app/screens/tip_screen/tip_screen";
import { getFilledOrder, setupPosEnv } from "../utils";

export const CustomerDisplayAssertions = {
    async waitAndExpect(selector, count = 1) {
        await waitFor(selector);
        expect(selector).toHaveCount(count);
    },

    async hasOrderLine({ productName, price, quantity, priceUnit, withClass = "", withoutClass }) {
        let selector = `li.o_customer_display_orderline${withClass}`;
        if (withoutClass) {
            selector += `:not(${withoutClass})`;
        }
        if (productName) {
            selector += `:has(.product-name:contains(${productName}))`;
        }
        if (price) {
            selector += `:has(.product-price:contains(${price}))`;
        }
        if (quantity) {
            selector += `:has(.qty:contains("${quantity}"))`;
        }
        if (priceUnit) {
            selector += `:has(.price-per-unit:contains("${priceUnit}"))`;
        }
        await this.waitAndExpect(selector);
    },

    async hasPaymentLine(name, amount) {
        let selector = `.o_customer_display_payment_line:has(div:contains(${name}))`;
        if (amount) {
            selector += `:has(div:contains('${amount}'))`;
        }
        await this.waitAndExpect(selector);
    },

    async hasOrderlineCount(count) {
        await runAllTimers();
        expect("li.o_customer_display_orderline").toHaveCount(count);
    },

    async hasTotal({ total, subtotal, taxes, changes }) {
        const totalSelector = (name, amount) =>
            `.o_customer_display_total:has(div.row:contains(${name} $ ${amount}))`;
        await this.waitAndExpect(totalSelector("Total", total));
        subtotal && expect(totalSelector("Subtotal", subtotal)).toBeDisplayed();
        taxes && expect(totalSelector("Taxes", taxes)).toBeDisplayed();
        changes && expect(totalSelector("Changes", changes)).toBeDisplayed();
    },

    async checkWelcome() {
        await this.waitAndExpect("h1:contains('Welcome')");
    },
    async checkThankyou() {
        await this.waitAndExpect(".feedback-summary");
    },
    async checkScreenSaver() {
        await this.waitAndExpect("div.login-overlay");
    },
};

const mockCustomerDisplayConnection = (display) => {
    // Deliver the payload without relying on a real connection. The terminal and
    // the display hold two distinct BroadcastChannel objects, so a message posted
    // by one does reach the other within the same context.
    patch(CustomerDisplayTerminalPlugin.prototype, {
        send(payload) {
            // Untracked: the display is another page, its state must not rerun terminal effects.
            untrack(() => display._onDataReceived(JSON.stringify(payload)));
        },
        // Nothing announces itself over a mocked connection, so consider the
        // mounted display connected.
        get hasConnectedDisplay() {
            return true;
        },
    });
};

export const setupCustomerDisplay = async () => {
    const store = await setupPosEnv();
    store.router.currentScreen.set("ProductScreen");
    const display = await mountWithCleanup(CustomerDisplay);
    mockCustomerDisplayConnection(display.customerDisplay);

    const order = store.addNewOrder();
    store.setOrder(order);
    await CustomerDisplayAssertions.checkWelcome();
    return [store, order, display.customerDisplay];
};

export const TIP_TERMINAL = ".o_pos_tip_screen";
export const TIP_DISPLAY = ".o_customer_display_tip_screen";

export async function setupTipScreen() {
    const [store, , display] = await setupCustomerDisplay();
    Object.assign(store.config, {
        iface_tipproduct: true,
        set_tip_after_payment: true,
        tip_percentage_1: 10,
        tip_percentage_2: 20,
        tip_percentage_3: 30,
    });
    // Deliver the display's tip actions to the terminal, as the bus would.
    patch(CustomerDisplayPlugin.prototype, {
        async sendAction(type, data) {
            store.customerDisplay._onAction({ type, data });
        },
    });

    const order = await getFilledOrder(store);
    store.setOrder(order);
    order.addPaymentline(store.models["pos.payment.method"].get(2));
    await store.validateOrder();
    expect(store.router.currentScreen()).toBe("TipScreen");

    patch(TipScreen.prototype, { async printTipReceipt() {} });
    const screen = await mountWithCleanup(TipScreen, {
        props: store.router.currentScreenParams(),
    });
    await waitFor(TIP_DISPLAY);
    return { store, order, screen, display };
}

export const clickButton = (scope, buttonClass) =>
    contains(`${scope} button.${buttonClass}`).click();

export const clickPercentage = (scope, percentage) =>
    contains(`${scope} .percentage-amounts button:contains(${percentage})`).click();

export function expectTip(scope, { percentage = null, amount }) {
    const selected = `${scope} .percentage-amounts button.border-primary`;
    if (percentage) {
        expect(selected).toHaveText(new RegExp(percentage));
    } else {
        expect(selected).toHaveCount(0);
    }
    if (amount !== undefined) {
        expect(`${scope} input`).toHaveValue(amount);
    }
}

export const typeOnDisplay = (amount) =>
    contains(`${TIP_DISPLAY} input`).edit(amount, { confirm: false });

export async function askLargeTip() {
    await typeOnDisplay("1000");
    await clickButton(TIP_DISPLAY, "settle");
    await waitFor(".modal");
}

export function showTipScreenOnDisplay(display, orderUuid) {
    // Through the BroadcastChannel fallback, used when the terminal cannot reach the server.
    const data = JSON.stringify({
        tipScreen: {
            orderUuid,
            overallAmount: "$ 10.00",
            tipSubText: "",
            percentageTips: [{ percentage: "10%", amount: "$ 1.00" }],
            inputTipAmount: "",
            selectedPercentage: null,
            isSettling: false,
            confirmation: null,
            currencySymbol: "$",
        },
    });
    display.channel.onmessage(new MessageEvent("message", { data }));
}
