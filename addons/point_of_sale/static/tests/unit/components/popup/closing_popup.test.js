import { test, expect } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import {
    contains,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { currencies } from "@web/core/currency";
import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

const getProps = (overrides = {}) => ({
    orders_details: { quantity: 0, amount: 0 },
    opening_notes: "",
    default_cash_details: {
        id: 1,
        name: "Cash",
        amount: 0,
        opening: 0,
        moves: [],
        payment_amount: 0,
    },
    non_cash_payment_methods: [],
    is_manager: false,
    amount_authorized_diff: null,
    close: () => {},
    ...overrides,
});

test("payment method helpers", async () => {
    await setupPosEnv();

    const paymentMethods = [
        { id: 10, name: "Card A", type: "bank", number: 1, amount: 12 },
        { id: 11, name: "Card B", type: "bank", number: 0, amount: 20 },
        { id: 12, name: "Cash B", type: "cash", number: 1, amount: 5 },
        { id: 13, name: "Later", type: "pay_later", number: 1, amount: 7 },
    ];

    const popup = await mountWithCleanup(ClosePosPopup, {
        props: getProps({ non_cash_payment_methods: paymentMethods }),
    });

    expect(popup.validPms.map((pm) => pm.id)).toEqual([10, 12]);
    expect(popup.isTheLastPM(paymentMethods[0])).toBe(false);
    expect(popup.isTheLastPM(paymentMethods[2])).toBe(true);
    expect(popup.isOnePmUsed()).toBe(false);

    const popupWithoutValid = await mountWithCleanup(ClosePosPopup, {
        props: getProps({
            non_cash_payment_methods: [
                { id: 20, name: "Loyalty", type: "pay_later", number: 0, amount: 3 },
            ],
        }),
    });

    expect(popupWithoutValid.validPms).toEqual([]);
    expect(popupWithoutValid.isOnePmUsed()).toBe(true);
});

test("validPms includes bank/cash methods with more than one payment", async () => {
    // Regression: previously number == 1 was required, so PMs with number > 1 were excluded.
    await setupPosEnv();

    const paymentMethods = [
        { id: 10, name: "Card A", type: "bank", number: 3, amount: 60 },
        { id: 11, name: "Cash B", type: "cash", number: 2, amount: 30 },
        { id: 12, name: "Later", type: "pay_later", number: 5, amount: 10 },
    ];

    const popup = await mountWithCleanup(ClosePosPopup, {
        props: getProps({ non_cash_payment_methods: paymentMethods }),
    });

    expect(popup.validPms.map((pm) => pm.id)).toEqual([10, 11]);
});

test("counted cash of a currency without decimals is not read as decimals", async () => {
    const store = await setupPosEnv();
    store.config.cash_control = true;
    patchWithCleanup(currencies[store.config.currency_id.id], { digits: [69, 0] });
    store.currency.decimal_places = 0;

    const popup = await mountWithCleanup(ClosePosPopup, {
        props: getProps({
            default_cash_details: { ...getProps().default_cash_details, amount: 2000 },
        }),
    });

    expect(popup.state.payments[1].counted).toBe("2,000");
    expect(popup.getDifference(1)).toBe(0);
    expect(popup.parseValidCounted("2,000")).toBe(2000);
});

test("closing the register blocks the UI while the session closes", async () => {
    await setupPosEnv();
    const closing = Promise.withResolvers();
    onRpc("pos.session", "close_session_from_ui", async () => {
        expect.step("close_session_from_ui");
        await closing.promise;
        return { status: false };
    });
    await mountWithCleanup(ClosePosPopup, { props: getProps() });

    await contains(".close-pos-popup button:contains('Close Register')").click();
    await expect.waitForSteps(["close_session_from_ui"]);
    await animationFrame();
    expect(".o_blockUI").toHaveCount(1);

    closing.resolve();
    await animationFrame();
    expect(".o_blockUI").toHaveCount(0);
});

test("closing note is sent with the closing of the session", async () => {
    await setupPosEnv();
    onRpc("pos.session", "close_session_from_ui", ({ kwargs }) => {
        expect.step(kwargs.context.closing_notes);
        return { status: false };
    });
    const popup = await mountWithCleanup(ClosePosPopup, { props: getProps() });
    popup.state.notes = "Closing early today";

    await popup.closeSession();
    expect.verifySteps(["Closing early today"]);
});
